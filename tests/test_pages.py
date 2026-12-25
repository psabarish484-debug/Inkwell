"""Server-rendered pages, security headers, redirects and the demo seed."""

from __future__ import annotations

import re

from app.extensions import db
from app.models import Comment, Post, Tag, User
from app.seed import SEED_COMMENTS, SEED_POSTS, SEED_USERS, seed_if_empty


def assert_no_inline_scripts(html: str) -> None:
    scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", html, flags=re.S | re.I)
    assert scripts, "expected at least one external script tag"
    for attrs, body in scripts:
        assert "src=" in attrs, f"inline <script> found without src: {attrs!r}"
        assert body.strip() == "", "inline script contents are blocked by CSP"


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "database": "connected"}
    assert response.headers["Cache-Control"] == "no-store"


def test_home_page_renders_latest_published_posts_only(client, make_user, make_post):
    writer = make_user(username="ada", display_name="Ada Lovelace")
    make_post(owner=writer, title="Newest Published Story", published=True, tags=["Python"])
    make_post(owner=writer, title="Older Published Story", published=True)
    make_post(owner=writer, title="Secret Draft Story", published=False)

    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert "Ideas," in html and "compiled." in html
    assert "Newest Published Story" in html
    assert "Older Published Story" in html
    assert "Secret Draft Story" not in html
    assert '<canvas id="bg-canvas">' in html
    assert "data-hero-terminal" in html
    assert 'data-live-ticker' in html
    assert "js/early.js" in html and "js/app.js" in html and "js/background.js" in html
    assert html.count('<article class="post-card ') == 2
    # First (wide) card also carries the draft badge only when relevant.
    assert "Draft preview" not in html
    assert_no_inline_scripts(html)


def test_home_page_empty_state(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "The network is quiet" in html
    assert "Start writing" in html


def test_explore_search_filter_and_draft_exclusion(client, make_user, make_post):
    writer = make_user(username="ada")
    make_post(owner=writer, title="Flask Blueprint Patterns", tags=["Python", "Backend"])
    make_post(owner=writer, title="CSS Motion Craft", tags=["Frontend"], content="Animation timing and easing for interfaces that feel intentional and calm.")

    listing = client.get("/explore").get_data(as_text=True)
    assert "Flask Blueprint Patterns" in listing
    assert "CSS Motion Craft" in listing
    assert listing.count('<article class="post-card ') == 2

    found = client.get("/explore?q=motion").get_data(as_text=True)
    assert "CSS Motion Craft" in found
    assert "Flask Blueprint Patterns" not in found
    assert "1 result" in found

    tagged = client.get("/explore?tag=frontend").get_data(as_text=True)
    assert "CSS Motion Craft" in tagged
    assert "Flask Blueprint Patterns" not in tagged
    assert "in <strong>#Frontend</strong>" in tagged
    assert "tag-pill is-active" in tagged

    none_found = client.get("/explore?q=zzzz-no-match").get_data(as_text=True)
    assert "No signal found." in none_found
    assert "0 results" in none_found

    unknown_tag = client.get("/explore?tag=unknown-channel").get_data(as_text=True)
    assert "in unknown channel" in unknown_tag
    assert "No signal found." in unknown_tag

    # Drafts never leak into listing, search or tag filters.
    make_post(owner=writer, title="Zebra Draft Secret", published=False, tags=["Frontend"])
    for url in ("/explore", "/explore?q=zebra", "/explore?tag=frontend"):
        html = client.get(url).get_data(as_text=True)
        assert "Zebra Draft Secret" not in html


def test_explore_pagination(client, make_user, make_post):
    writer = make_user(username="ada")
    for index in range(8):
        make_post(owner=writer, title=f"Paginated Story Number {index}")

    first = client.get("/explore").get_data(as_text=True)
    assert first.count('<article class="post-card ') == 6
    assert "8 results" in first
    assert 'aria-label="Next page"' in first
    assert 'page=2' in first

    second = client.get("/explore?page=2").get_data(as_text=True)
    assert second.count('<article class="post-card ') == 2
    assert 'aria-label="Previous page"' in second
    assert 'aria-current="page">2<' in second


def test_post_detail_renders_markdown_toc_code_and_related(client, make_user, make_post):
    writer = make_user(username="ada", display_name="Ada Lovelace")
    content = (
        "An opening paragraph that is long enough to be useful and friendly.\n\n"
        "## Section One\n\n"
        "Some **bold** ideas and a [link](https://example.com).\n\n"
        "### Nested Detail\n\n"
        "```python\ndef greet(name):\n    return f'hello {name}'\n```\n\n"
        "| Feature | Status |\n| ------- | ------ |\n| API | Ready |\n"
    )
    post = make_post(owner=writer, title="Deep Dive Article", content=content, tags=["Python", "API Design"])
    make_post(owner=writer, title="Related Older Post", content="Another long enough body for the related sidebar listing.")

    response = client.get(f"/posts/{post.slug}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert "Deep Dive Article" in html
    assert '<h1 class="article-title">Deep Dive Article</h1>' in html
    assert "Section One" in html and 'id="section-one"' in html
    assert "<strong>bold</strong>" in html
    assert 'href="https://example.com"' in html
    assert 'class="highlight"' in html
    assert "def" in html and "greet" in html
    assert '<div class="table-scroll"><table>' in html
    assert 'class="toc"' in html and 'href="#section-one"' in html
    assert "Nested Detail" in html
    assert "Related Older Post" in html
    assert "ON THIS PAGE" in html
    assert "data-post-page" in html
    assert f'data-post-slug="{post.slug}"' in html
    # Logged-out visitors get the sign-in prompt instead of a comment form.
    assert "Log in to join the discussion" in html
    assert 'article:published_time' in html
    assert re.search(r'article:published_time" content="\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"', html)
    assert "js/post.js" in html
    assert_no_inline_scripts(html)


def test_post_detail_renders_sanitized_content_and_escaped_title(client, make_user, make_post):
    writer = make_user(username="ada")
    content = (
        "Intro paragraph with enough words to pass validation checks easily.\n\n"
        "<script>alert('pwned')</script>\n\n"
        "<img src=x onerror=alert(1)>\n\n"
        "[click](javascript:alert(2))\n\n"
        "## Real Heading\n\nBody text here.\n"
    )
    post = make_post(owner=writer, title='Tricky <em>Title</em> & "Quotes"', content=content)

    html = client.get(f"/posts/{post.slug}").get_data(as_text=True)
    assert "Tricky &lt;em&gt;Title&lt;/em&gt; &amp; &#34;Quotes&#34;" in html
    assert "<em>Title</em>" not in html
    # Disallowed tags are stripped; any leftover text is inert and never parsed as HTML.
    assert "<script>alert" not in html
    assert "onerror" not in html.lower()
    assert "javascript:" not in html.lower()
    assert 'id="real-heading"' in html
    assert_no_inline_scripts(html)


def test_post_detail_authored_controls_for_logged_in_owner(client, make_user, make_post, login):
    owner = make_user(username="ada", display_name="Ada Lovelace")
    post = make_post(owner=owner, title="Owned Post", published=True)

    assert login("ada").status_code == 200
    html = client.get(f"/posts/{post.slug}").get_data(as_text=True)
    assert "data-comment-form" in html
    assert "Add to the discussion" in html
    assert f'data-delete-post="{post.slug}"' in html
    assert f'href="/posts/{post.slug}/edit"' in html
    assert f'data-current-user-id="{owner.id}"' in html
    assert 'data-post-published="true"' in html
    assert_no_inline_scripts(html)


def test_draft_preview_is_private_to_owner(client, make_user, make_post, login):
    owner = make_user(username="ada", display_name="Ada Lovelace")
    draft = make_post(owner=owner, title="Unpublished Draft", published=False)

    anonymous = client.get(f"/posts/{draft.slug}")
    assert anonymous.status_code == 404
    html = anonymous.get_data(as_text=True)
    assert "Lost in the network" in html
    assert "Unpublished Draft" not in html

    other = make_user(username="grace")
    assert login("grace").status_code == 200
    assert client.get(f"/posts/{draft.slug}").status_code == 404
    client.post("/api/auth/logout")

    assert login("ada").status_code == 200
    preview = client.get(f"/posts/{draft.slug}")
    assert preview.status_code == 200
    html = preview.get_data(as_text=True)
    assert "DRAFT PREVIEW" in html
    assert "Only you can see this post right now" in html
    assert "Open editor" in html
    assert 'data-post-published="false"' in html
    assert "Discussion is paused on drafts" in html
    assert "data-comment-form" not in html


def test_post_detail_views_increment_once_per_session(client, app, make_user, make_post):
    writer = make_user(username="ada")
    post = make_post(owner=writer, title="View Counter Post")

    first = client.get(f"/posts/{post.slug}")
    second = client.get(f"/posts/{post.slug}")
    assert first.status_code == 200 and second.status_code == 200

    db.session.expire_all()
    assert db.session.get(Post, post.id).views == 1

    fresh_client = app.test_client()
    third = fresh_client.get(f"/posts/{post.slug}")
    assert third.status_code == 200
    db.session.expire_all()
    assert db.session.get(Post, post.id).views == 2


def test_protected_pages_redirect_to_login(client):
    for url in ("/write", "/dashboard", "/posts/some-post/edit"):
        response = client.get(url)
        assert response.status_code == 302, url
        assert "/login" in response.headers["Location"], url
        assert "next=" in response.headers["Location"], url


def test_dashboard_lists_only_current_users_posts(client, make_user, make_post, login):
    ada = make_user(username="ada", display_name="Ada Lovelace")
    grace = make_user(username="grace")
    make_post(owner=ada, title="My Published Piece", published=True)
    make_post(owner=ada, title="My Private Draft", published=False)
    make_post(owner=grace, title="Grace Private Draft", published=False)

    assert login("ada").status_code == 200
    response = client.get("/dashboard")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "COMMAND CENTER" in html
    assert 'Welcome back, <span class="text-gradient">Ada.</span>' in html
    assert "My Published Piece" in html
    assert "My Private Draft" in html
    assert "Grace Private Draft" not in html
    assert ">Draft<" in html or "Draft" in html
    assert "Published" in html
    assert html.count("data-dashboard-row") == 2
    assert f'data-delete-post="{Post.query.filter_by(title="My Private Draft").first().slug}"' in html
    assert_no_inline_scripts(html)


def test_dashboard_empty_state(client, make_user, login):
    make_user(username="ada", display_name="Ada Lovelace")
    assert login("ada").status_code == 200
    html = client.get("/dashboard").get_data(as_text=True)
    assert "Your lab is empty." in html
    assert "Write your first post" in html


def test_profile_shows_published_posts_only(client, make_user, make_post, login):
    ada = make_user(username="ada", display_name="Ada Lovelace", bio="Writes about distributed systems and calm APIs.")
    grace = make_user(username="grace")
    make_post(owner=ada, title="Ada Public Post", published=True)
    make_post(owner=ada, title="Ada Private Draft", published=False)
    make_post(owner=grace, title="Grace Public Post", published=True)

    response = client.get("/authors/ada")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Ada Lovelace" in html
    assert "@ada" in html
    assert "Writes about distributed systems and calm APIs." in html
    assert "Ada Public Post" in html
    assert "Ada Private Draft" not in html
    assert "Grace Public Post" not in html
    assert "1</strong> published post" in html

    # Username lookup is case-insensitive.
    assert client.get("/authors/ADA").status_code == 200
    assert client.get("/authors/nobody-here").status_code == 404

    # The owner sees management actions; visitors do not.
    assert "New post" not in html
    assert login("ada").status_code == 200
    own = client.get("/authors/ada").get_data(as_text=True)
    assert "New post" in own
    assert "Dashboard" in own


def test_write_page_and_edit_permissions(client, make_user, make_post, login):
    ada = make_user(username="ada", display_name="Ada Lovelace")
    make_user(username="grace")
    post = make_post(owner=ada, title="Editable Piece", content="## Editable Heading\n\nOriginal body content that is long enough.", tags=["Python"])
    draft = make_post(owner=ada, title="Editable Draft", published=False)

    assert login("ada").status_code == 200

    write = client.get("/write")
    assert write.status_code == 200
    write_html = write.get_data(as_text=True)
    assert 'data-mode="create"' in write_html
    assert 'id="editor-form"' in write_html
    assert "js/editor.js" in write_html
    assert "data-editor-toolbar" in write_html
    assert "data-suggest-tag" in write_html
    assert "Write something" in write_html

    edit = client.get(f"/posts/{post.slug}/edit")
    assert edit.status_code == 200
    edit_html = edit.get_data(as_text=True)
    assert 'data-mode="edit"' in edit_html
    assert f'data-slug="{post.slug}"' in edit_html
    assert "Editable Piece" in edit_html
    assert "## Editable Heading" in edit_html
    assert "Python" in edit_html
    assert "Update post" in edit_html
    assert "data-editor-preview" in edit_html
    assert "Heading" in edit_html  # server-rendered initial preview
    assert_no_inline_scripts(edit_html)

    draft_edit = client.get(f"/posts/{draft.slug}/edit")
    assert draft_edit.status_code == 200
    assert "Only you can see this draft" in draft_edit.get_data(as_text=True)

    assert client.get("/posts/no-such-post/edit").status_code == 404
    client.post("/api/auth/logout")

    assert login("grace").status_code == 200
    forbidden = client.get(f"/posts/{post.slug}/edit")
    assert forbidden.status_code == 403
    assert "Access denied" in forbidden.get_data(as_text=True)


def test_auth_pages_redirect_authenticated_users_and_show_demo_hint(client, make_user, login):
    login_page = client.get("/login")
    assert login_page.status_code == 200
    html = login_page.get_data(as_text=True)
    assert "Sign in to NEXLOG" in html
    assert "demo" in html and "demo1234" in html
    assert 'data-fill-demo="demo|demo1234"' in html
    assert 'name="csrf_token"' in html
    assert 'data-toggle-password' in html
    assert_no_inline_scripts(html)

    register_page = client.get("/register")
    assert register_page.status_code == 200
    register_html = register_page.get_data(as_text=True)
    assert "Create your account" in register_html
    assert 'name="confirm_password"' in register_html
    assert 'name="csrf_token"' in register_html

    make_user(username="ada")
    assert login("ada").status_code == 200
    assert client.get("/login").status_code == 302
    assert client.get("/login").headers["Location"].endswith("/dashboard")
    assert client.get("/register").status_code == 302
    unsafe = client.get("/login?next=//evil.example")
    assert unsafe.status_code == 302
    assert unsafe.headers["Location"].endswith("/dashboard")
    safe = client.get("/login?next=/write")
    assert safe.status_code == 302
    assert safe.headers["Location"].endswith("/write")


def test_error_pages_render_themed_html(client):
    missing = client.get("/this/route/does/not/exist")
    assert missing.status_code == 404
    html = missing.get_data(as_text=True)
    assert "Lost in the network" in html
    assert "error-code" in html
    assert "Back to home" in html
    assert "SIGNAL LOST" in html
    assert_no_inline_scripts(html)

    # A non-API method error renders HTML, not JSON.
    wrong_method = client.post("/explore")
    assert wrong_method.status_code == 405
    assert "Method not allowed" in wrong_method.get_data(as_text=True)


def test_static_assets_are_served(client):
    css = client.get("/static/css/style.css")
    assert css.status_code == 200
    css_text = css.get_data(as_text=True)
    assert ".hero-title" in css_text and ".comment-body" in css_text and "prefers-reduced-motion" in css_text
    assert "PART3" not in css_text

    for asset in (
        "js/early.js",
        "js/app.js",
        "js/background.js",
        "js/editor.js",
        "js/post.js",
        "img/favicon.svg",
        "img/covers/cover-01.svg",
        "img/covers/cover-06.svg",
    ):
        response = client.get(f"/static/{asset}")
        assert response.status_code == 200, asset
        assert len(response.get_data()) > 50, asset


def test_security_headers_on_pages_api_and_static(client):
    checks = [
        client.get("/"),
        client.get("/api/posts"),
        client.get("/static/css/style.css"),
        client.get("/definitely-missing"),
    ]
    for response in checks:
        headers = response.headers
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["X-Frame-Options"] == "DENY"
        assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert "camera=()" in headers["Permissions-Policy"]
        csp = headers["Content-Security-Policy"]
        assert "default-src 'self'" in csp
        assert "script-src 'self'" in csp
        assert "script-src 'self' 'unsafe-inline'" not in csp
        assert "frame-ancestors 'none'" in csp
        assert "base-uri 'self'" in csp
        assert "form-action 'self'" in csp
        assert "connect-src 'self'" in csp
        assert "fonts.gstatic.com" in csp
        assert "https://fonts.googleapis.com" in csp


def test_seed_demo_content_is_complete_and_idempotent(app):
    assert seed_if_empty() is True
    assert seed_if_empty() is False

    assert User.query.count() == len(SEED_USERS) == 6
    assert Post.query.count() == len(SEED_POSTS) == 9
    assert Post.query.filter_by(published=True).count() == 8
    assert Post.query.filter_by(published=False).count() == 1
    assert Comment.query.count() == len(SEED_COMMENTS) == 16
    assert Tag.query.count() >= 10

    demo = User.query.filter_by(username="demo").first()
    assert demo is not None
    assert demo.check_password("demo1234")
    assert demo.email == "demo@nexlog.dev"
    assert demo.posts, "demo should own posts for the dashboard demo"
    assert any(not post.published for post in demo.posts), "demo should own a draft to preview"
    assert demo.comments, "demo should own comments to manage"

    # Every seeded post has a unique slug, a non-empty excerpt and valid tags.
    slugs = [post.slug for post in Post.query.all()]
    assert len(slugs) == len(set(slugs))
    for post in Post.query.all():
        assert len(post.title) >= 3
        assert len(post.excerpt) > 20
        assert len(post.content) >= 200
        assert 1 <= len(post.tags) <= 5
        assert post.author is not None
        assert post.reading_time >= 1

    # Seeded covers all resolve to files that exist in the static folder.
    import os

    from flask import current_app

    for post in Post.query.filter(Post.cover_image.isnot(None)).all():
        assert post.cover_image.startswith("/static/")
        path = os.path.join(current_app.static_folder, post.cover_image[len("/static/"):].replace("/", os.sep))
        assert os.path.isfile(path), path

    # Seed authors other than demo have no draft.
    for user in User.query.filter(User.username != "demo").all():
        assert all(post.published for post in user.posts)
