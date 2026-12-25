"""Hidden operator console: /ops-23 (reachable by typing "23" on the site).

Authentication is env-driven and deliberately separate from normal user
accounts: ``ADMIN_USERNAME`` (default ``admin``) and ``ADMIN_PASSWORD`` must be
set for the console to unlock. No public template links here, and responses are
marked ``no-store`` + ``noindex``.
"""

from __future__ import annotations

import hmac
import os
import re
import time
from functools import wraps

from email_validator import EmailNotValidError, validate_email
from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from .extensions import db
from .models import Comment, Post, Tag, User, utcnow
from .utils import (
    clean_tag_pairs,
    is_safe_image_url,
    make_excerpt,
    render_markdown,
    resolve_tags,
    slugify,
    unique_post_slug,
)

admin_bp = Blueprint("admin", __name__, url_prefix="/ops-23")

ADMIN_SESSION_SECONDS = 8 * 60 * 60
ADMIN_MAX_FAILURES = 5
ADMIN_LOCK_SECONDS = 300
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,24}$")


# ---------------------------------------------------------------------------
# Authentication helpers
# ---------------------------------------------------------------------------


def _admin_credentials() -> tuple[str, str]:
    username = (os.getenv("ADMIN_USERNAME") or "admin").strip() or "admin"
    password = os.getenv("ADMIN_PASSWORD") or ""
    return username, password


def admin_is_configured() -> bool:
    return bool((os.getenv("ADMIN_PASSWORD") or "").strip())


def admin_is_authenticated() -> bool:
    if not admin_is_configured():
        return False
    if session.get("admin_ok") is not True:
        return False
    started = session.get("admin_at")
    if isinstance(started, bool) or not isinstance(started, (int, float)):
        return False
    if time.time() - started > ADMIN_SESSION_SECONDS:
        session.pop("admin_ok", None)
        session.pop("admin_at", None)
        return False
    return True


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not admin_is_authenticated():
            return redirect(url_for("admin.login"))
        return view(*args, **kwargs)

    return wrapped


@admin_bp.context_processor
def inject_admin_state():
    return {"admin_authed": admin_is_authenticated()}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _get_post_or_404(post_id: int) -> Post:
    post = db.session.get(Post, post_id)
    if post is None:
        abort(404)
    return post


def _get_user_or_404(user_id: int) -> User:
    user = db.session.get(User, user_id)
    if user is None:
        abort(404)
    return user


def _get_comment_or_404(comment_id: int) -> Comment:
    comment = db.session.get(Comment, comment_id)
    if comment is None:
        abort(404)
    return comment


def _author_options() -> list[User]:
    return User.query.order_by(User.username.asc()).all()


def _cleanup_orphan_tags() -> None:
    orphans = Tag.query.filter(~Tag.posts.any()).all()
    if not orphans:
        return
    for tag in orphans:
        db.session.delete(tag)
    db.session.commit()


def _post_form_values(post: Post | None) -> dict:
    if post is None:
        return {
            "title": "",
            "slug": "",
            "excerpt": "",
            "content": "",
            "cover_image": "",
            "tags": "",
            "author_id": "",
            "published": True,
        }
    return {
        "title": post.title,
        "slug": post.slug,
        "excerpt": post.excerpt,
        "content": post.content,
        "cover_image": post.cover_image or "",
        "tags": ", ".join(tag.name for tag in post.tags),
        "author_id": post.author_id,
        "published": post.published,
    }


def _submitted_post_values() -> dict:
    return {
        "title": request.form.get("title", ""),
        "slug": request.form.get("slug", ""),
        "excerpt": request.form.get("excerpt", ""),
        "content": request.form.get("content", ""),
        "cover_image": request.form.get("cover_image", ""),
        "tags": request.form.get("tags", ""),
        "author_id": request.form.get("author_id", ""),
        "published": "published" in request.form,
    }


def _validate_post_form(data, post: Post | None = None):
    errors: dict[str, str] = {}

    raw_title = data.get("title") if isinstance(data.get("title"), str) else ""
    title = " ".join(raw_title.split())
    if len(title) < 3 or len(title) > 140:
        errors["title"] = "Title must be 3–140 characters."

    raw_content = data.get("content") if isinstance(data.get("content"), str) else ""
    content = raw_content.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(content) < 20:
        errors["content"] = "Write at least 20 characters of Markdown."
    elif len(content) > 30000:
        errors["content"] = "Content must be 30,000 characters or fewer."

    raw_excerpt = data.get("excerpt") if isinstance(data.get("excerpt"), str) else ""
    excerpt = " ".join(raw_excerpt.split())
    if len(excerpt) > 280:
        errors["excerpt"] = "Excerpt must be 280 characters or fewer."
    elif not excerpt and "content" not in errors:
        excerpt = make_excerpt(content)

    raw_cover = data.get("cover_image") if isinstance(data.get("cover_image"), str) else ""
    cover = raw_cover.strip()
    if cover and not is_safe_image_url(cover):
        errors["cover_image"] = "Use an http(s) URL or a /static/ image path."

    raw_slug = data.get("slug") if isinstance(data.get("slug"), str) else ""
    raw_slug = raw_slug.strip()
    if raw_slug:
        slug = slugify(raw_slug, max_length=120, fallback="")
        if len(slug) < 2:
            errors["slug"] = "Use a valid URL slug (letters, numbers and dashes)."
    elif post is not None:
        slug = post.slug
    else:
        slug = unique_post_slug(title or "post")
    if "slug" not in errors and slug:
        existing = Post.query.filter(Post.slug == slug)
        if post is not None:
            existing = existing.filter(Post.id != post.id)
        if existing.first() is not None:
            errors["slug"] = "That slug is already in use."

    raw_author = data.get("author_id")
    try:
        author_id = int(raw_author)
    except (TypeError, ValueError):
        author_id = None
    author = db.session.get(User, author_id) if author_id else None
    if author is None:
        errors["author_id"] = "Choose a valid author for this post."

    tag_pairs, tag_error = clean_tag_pairs(data.get("tags") or "")
    if tag_error:
        errors["tags"] = tag_error

    published = data.get("published") in {"1", "true", "on", "yes", True}

    fields = {
        "title": title,
        "slug": slug,
        "excerpt": excerpt,
        "content": content,
        "cover_image": cover or None,
        "author_id": author.id if author is not None else None,
        "published": published,
    }
    return fields, tag_pairs or [], errors


def _user_form_values(user: User | None) -> dict:
    if user is None:
        return {"username": "", "display_name": "", "email": "", "bio": ""}
    return {
        "username": user.username,
        "display_name": user.display_name,
        "email": user.email,
        "bio": user.bio,
    }


def _submitted_user_values() -> dict:
    return {
        "username": request.form.get("username", ""),
        "display_name": request.form.get("display_name", ""),
        "email": request.form.get("email", ""),
        "bio": request.form.get("bio", ""),
    }


def _validate_user_form(data, user: User | None = None):
    errors: dict[str, str] = {}

    raw_username = data.get("username") if isinstance(data.get("username"), str) else ""
    username = raw_username.strip()
    if not USERNAME_RE.fullmatch(username):
        errors["username"] = "Use 3–24 letters, numbers or underscores."
    else:
        existing = User.query.filter(func.lower(User.username) == username.lower())
        if user is not None:
            existing = existing.filter(User.id != user.id)
        if existing.first() is not None:
            errors["username"] = "That username is already taken."

    raw_display = data.get("display_name") if isinstance(data.get("display_name"), str) else ""
    display_name = " ".join(raw_display.split())
    if not display_name:
        display_name = username or "Writer"
    elif len(display_name) > 60:
        errors["display_name"] = "Display name must be 60 characters or fewer."

    raw_email = data.get("email") if isinstance(data.get("email"), str) else ""
    email_input = raw_email.strip().lower()
    email = ""
    if not email_input:
        errors["email"] = "Enter an email address."
    else:
        try:
            email = validate_email(email_input, check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            errors["email"] = "Enter a valid email address."
    if email and "email" not in errors:
        existing = User.query.filter(func.lower(User.email) == email.lower())
        if user is not None:
            existing = existing.filter(User.id != user.id)
        if existing.first() is not None:
            errors["email"] = "An account with that email already exists."

    raw_bio = data.get("bio") if isinstance(data.get("bio"), str) else ""
    bio = " ".join(raw_bio.split())
    if len(bio) > 280:
        errors["bio"] = "Bio must be 280 characters or fewer."

    password = data.get("password") if isinstance(data.get("password"), str) else ""
    if user is None:
        if not password:
            errors["password"] = "Choose a password."
        elif len(password) < 8:
            errors["password"] = "Password must be at least 8 characters."
        elif len(password) > 128:
            errors["password"] = "Password must be 128 characters or fewer."
    elif password:
        if len(password) < 8:
            errors["password"] = "Password must be at least 8 characters."
        elif len(password) > 128:
            errors["password"] = "Password must be 128 characters or fewer."

    fields = {
        "username": username,
        "display_name": display_name,
        "email": email,
        "bio": bio,
    }
    return fields, password, errors


# ---------------------------------------------------------------------------
# Login / logout
# ---------------------------------------------------------------------------


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if admin_is_authenticated():
        return redirect(url_for("admin.dashboard"))

    errors: dict[str, str] = {}
    locked = not admin_is_configured()
    username_value = ""

    if request.method == "POST":
        now = time.time()
        lock_until = session.get("admin_lock_until") or 0
        if not isinstance(lock_until, (int, float)) or isinstance(lock_until, bool):
            lock_until = 0

        if locked:
            errors["form"] = "The control room is locked on this deployment."
        elif lock_until > now:
            remaining = max(1, int(lock_until - now) + 1)
            errors["form"] = f"Too many attempts. Try again in {remaining} seconds."
        else:
            supplied_user = (request.form.get("username") or "").strip()
            supplied_pass = request.form.get("password") or ""
            expected_user, expected_pass = _admin_credentials()
            user_ok = hmac.compare_digest(
                supplied_user.encode("utf-8"), expected_user.encode("utf-8")
            )
            pass_ok = hmac.compare_digest(
                supplied_pass.encode("utf-8"), expected_pass.encode("utf-8")
            )
            if user_ok and pass_ok:
                session["admin_ok"] = True
                session["admin_at"] = int(time.time())
                session.pop("admin_fails", None)
                session.pop("admin_lock_until", None)
                flash("Control room unlocked.", "success")
                return redirect(url_for("admin.dashboard"))

            fails = session.get("admin_fails") or 0
            if not isinstance(fails, int):
                fails = 0
            fails += 1
            if fails >= ADMIN_MAX_FAILURES:
                session["admin_fails"] = 0
                session["admin_lock_until"] = now + ADMIN_LOCK_SECONDS
                errors["form"] = "Too many attempts. Control room locked for 5 minutes."
            else:
                session["admin_fails"] = fails
                remaining = ADMIN_MAX_FAILURES - fails
                suffix = "attempt" if remaining == 1 else "attempts"
                errors["form"] = f"Invalid admin credentials. {remaining} {suffix} left."
            username_value = supplied_user[:64]

    return render_template(
        "admin/login.html",
        errors=errors,
        locked=locked,
        username_value=username_value,
    )


@admin_bp.post("/logout")
def logout():
    for key in ("admin_ok", "admin_at", "admin_fails", "admin_lock_until"):
        session.pop(key, None)
    flash("Admin session locked.", "info")
    return redirect(url_for("admin.login"))


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------


@admin_bp.get("/")
@admin_required
def dashboard():
    total_views = (
        db.session.query(func.coalesce(func.sum(Post.views), 0)).scalar() or 0
    )
    stats = {
        "users": User.query.count(),
        "posts": Post.query.count(),
        "published": Post.query.filter(Post.published.is_(True)).count(),
        "drafts": Post.query.filter(Post.published.is_(False)).count(),
        "comments": Comment.query.count(),
        "views": int(total_views),
        "tags": Tag.query.count(),
    }
    recent_posts = (
        Post.query.order_by(Post.updated_at.desc(), Post.id.desc()).limit(6).all()
    )
    top_posts = (
        Post.query.order_by(Post.views.desc(), Post.id.desc()).limit(4).all()
    )
    recent_comments = (
        Comment.query.order_by(Comment.created_at.desc(), Comment.id.desc())
        .limit(5)
        .all()
    )
    return render_template(
        "admin/dashboard.html",
        stats=stats,
        recent_posts=recent_posts,
        top_posts=top_posts,
        recent_comments=recent_comments,
    )


# ---------------------------------------------------------------------------
# Posts
# ---------------------------------------------------------------------------


@admin_bp.get("/posts")
@admin_required
def posts():
    q = (request.args.get("q") or "").strip()[:80]
    status = request.args.get("status") or "all"
    if status not in {"all", "published", "draft"}:
        status = "all"
    page = max(1, request.args.get("page", 1, type=int) or 1)

    stmt = Post.query
    if status == "published":
        stmt = stmt.filter(Post.published.is_(True))
    elif status == "draft":
        stmt = stmt.filter(Post.published.is_(False))
    if q:
        like = f"%{q}%"
        stmt = stmt.filter(
            or_(
                Post.title.ilike(like),
                Post.slug.ilike(like),
                Post.excerpt.ilike(like),
                Post.author.has(
                    or_(User.username.ilike(like), User.display_name.ilike(like))
                ),
            )
        )

    pagination = stmt.order_by(Post.updated_at.desc(), Post.id.desc()).paginate(
        page=page, per_page=12, error_out=False
    )
    counts = {
        "all": Post.query.count(),
        "published": Post.query.filter(Post.published.is_(True)).count(),
        "draft": Post.query.filter(Post.published.is_(False)).count(),
    }
    return render_template(
        "admin/posts.html",
        posts=pagination.items,
        pagination=pagination,
        q=q,
        status=status,
        counts=counts,
    )


@admin_bp.route("/posts/new", methods=["GET", "POST"])
@admin_required
def create_post():
    authors = _author_options()
    if not authors:
        flash("Create at least one author account before writing a post.", "error")
        return redirect(url_for("admin.users"))

    default_author_id = authors[0].id
    if current_user.is_authenticated and any(
        author.id == current_user.id for author in authors
    ):
        default_author_id = current_user.id

    errors: dict[str, str] = {}
    form_data = _post_form_values(None)
    form_data["author_id"] = default_author_id

    if request.method == "POST":
        fields, tag_pairs, errors = _validate_post_form(request.form, post=None)
        if not errors:
            post = Post(
                title=fields["title"],
                slug=fields["slug"],
                excerpt=fields["excerpt"],
                content=fields["content"],
                cover_image=fields["cover_image"],
                published=fields["published"],
                author_id=fields["author_id"],
            )
            post.tags = []
            db.session.add(post)
            post.tags = resolve_tags(tag_pairs)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                errors["form"] = "Could not save the post — the slug may already be in use."
            else:
                flash(f"Post “{post.title}” created.", "success")
                return redirect(url_for("admin.posts"))
        form_data = _submitted_post_values()

    return render_template(
        "admin/post_form.html",
        post=None,
        form_data=form_data,
        authors=authors,
        errors=errors,
    )


@admin_bp.route("/posts/<int:post_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_post(post_id: int):
    post = _get_post_or_404(post_id)
    authors = _author_options()
    errors: dict[str, str] = {}
    form_data = _post_form_values(post)

    if request.method == "POST":
        fields, tag_pairs, errors = _validate_post_form(request.form, post=post)
        if not errors:
            for key, value in fields.items():
                setattr(post, key, value)
            post.tags = resolve_tags(tag_pairs)
            post.updated_at = utcnow()
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                errors["form"] = "Could not save the changes — please try again."
                post = _get_post_or_404(post_id)
            else:
                flash(f"Post “{post.title}” updated.", "success")
                return redirect(url_for("admin.posts"))
        form_data = _submitted_post_values()

    return render_template(
        "admin/post_form.html",
        post=post,
        form_data=form_data,
        authors=authors,
        errors=errors,
    )


@admin_bp.post("/posts/<int:post_id>/toggle")
@admin_required
def toggle_post(post_id: int):
    post = _get_post_or_404(post_id)
    post.published = not post.published
    post.updated_at = utcnow()
    db.session.commit()
    state = "published" if post.published else "moved to drafts"
    flash(f"“{post.title}” is now {state}.", "success")
    return redirect(url_for("admin.posts"))


@admin_bp.post("/posts/<int:post_id>/delete")
@admin_required
def delete_post(post_id: int):
    post = _get_post_or_404(post_id)
    title = post.title
    db.session.delete(post)
    db.session.commit()
    _cleanup_orphan_tags()
    flash(f"Post “{title}” deleted.", "success")
    return redirect(url_for("admin.posts"))


@admin_bp.get("/posts/<int:post_id>/preview")
@admin_required
def preview_post(post_id: int):
    post = _get_post_or_404(post_id)
    content_html, toc_html = render_markdown(post.content, with_toc=True)
    related = (
        Post.query.filter(
            Post.author_id == post.author_id,
            Post.published.is_(True),
            Post.id != post.id,
        )
        .order_by(Post.created_at.desc())
        .limit(3)
        .all()
    )
    author_posts_count = Post.query.filter_by(
        author_id=post.author_id, published=True
    ).count()
    return render_template(
        "post_detail.html",
        post=post,
        content_html=content_html,
        toc_html=toc_html,
        related=related,
        author_posts_count=author_posts_count,
        is_owner=False,
        is_draft_preview=not post.published,
        admin_preview=True,
    )


# ---------------------------------------------------------------------------
# Comments
# ---------------------------------------------------------------------------


@admin_bp.get("/comments")
@admin_required
def comments():
    q = (request.args.get("q") or "").strip()[:80]
    page = max(1, request.args.get("page", 1, type=int) or 1)

    stmt = Comment.query
    if q:
        like = f"%{q}%"
        stmt = stmt.filter(
            or_(
                Comment.body.ilike(like),
                Comment.author.has(
                    or_(User.username.ilike(like), User.display_name.ilike(like))
                ),
                Comment.post.has(Post.title.ilike(like)),
            )
        )

    pagination = stmt.order_by(Comment.created_at.desc(), Comment.id.desc()).paginate(
        page=page, per_page=15, error_out=False
    )
    return render_template(
        "admin/comments.html",
        comments=pagination.items,
        pagination=pagination,
        q=q,
        total=Comment.query.count(),
    )


@admin_bp.route("/comments/<int:comment_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_comment(comment_id: int):
    comment = _get_comment_or_404(comment_id)
    body = comment.body
    error = ""

    if request.method == "POST":
        body = (request.form.get("body") or "").replace("\r\n", "\n").strip()
        if not body:
            error = "Comment can't be empty."
        elif len(body) > 2000:
            error = "Comment must be 2,000 characters or fewer."
        else:
            comment.body = body
            comment.edited = True
            comment.updated_at = utcnow()
            db.session.commit()
            flash("Comment updated.", "success")
            return redirect(url_for("admin.comments"))

    return render_template(
        "admin/comment_form.html", comment=comment, body=body, error=error
    )


@admin_bp.post("/comments/<int:comment_id>/delete")
@admin_required
def delete_comment(comment_id: int):
    comment = _get_comment_or_404(comment_id)
    db.session.delete(comment)
    db.session.commit()
    flash("Comment deleted.", "success")
    return redirect(url_for("admin.comments"))


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


@admin_bp.get("/users")
@admin_required
def users():
    q = (request.args.get("q") or "").strip()[:80]
    page = max(1, request.args.get("page", 1, type=int) or 1)

    stmt = User.query
    if q:
        like = f"%{q}%"
        stmt = stmt.filter(
            or_(
                User.username.ilike(like),
                User.display_name.ilike(like),
                User.email.ilike(like),
            )
        )

    pagination = stmt.order_by(User.created_at.desc(), User.id.desc()).paginate(
        page=page, per_page=15, error_out=False
    )
    post_counts = dict(
        db.session.query(Post.author_id, func.count(Post.id))
        .group_by(Post.author_id)
        .all()
    )
    comment_counts = dict(
        db.session.query(Comment.author_id, func.count(Comment.id))
        .group_by(Comment.author_id)
        .all()
    )
    return render_template(
        "admin/users.html",
        users=pagination.items,
        pagination=pagination,
        post_counts=post_counts,
        comment_counts=comment_counts,
        q=q,
        total=User.query.count(),
    )


@admin_bp.route("/users/new", methods=["GET", "POST"])
@admin_required
def create_user():
    errors: dict[str, str] = {}
    form_data = _user_form_values(None)

    if request.method == "POST":
        fields, password, errors = _validate_user_form(request.form, user=None)
        if not errors:
            user = User(
                username=fields["username"],
                display_name=fields["display_name"],
                email=fields["email"],
                bio=fields["bio"],
            )
            user.set_password(password)
            db.session.add(user)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                errors["form"] = "That username or email was just taken."
            else:
                flash(f"Account @{user.username} created.", "success")
                return redirect(url_for("admin.users"))
        form_data = _submitted_user_values()

    return render_template(
        "admin/user_form.html", user=None, form_data=form_data, errors=errors
    )


@admin_bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_user(user_id: int):
    user = _get_user_or_404(user_id)
    errors: dict[str, str] = {}
    form_data = _user_form_values(user)

    if request.method == "POST":
        fields, password, errors = _validate_user_form(request.form, user=user)
        if not errors:
            for key, value in fields.items():
                setattr(user, key, value)
            if password:
                user.set_password(password)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                errors["form"] = "Could not save those account changes."
                user = _get_user_or_404(user_id)
            else:
                flash(f"Account @{user.username} updated.", "success")
                return redirect(url_for("admin.users"))
        form_data = _submitted_user_values()

    return render_template(
        "admin/user_form.html", user=user, form_data=form_data, errors=errors
    )


@admin_bp.post("/users/<int:user_id>/delete")
@admin_required
def delete_user(user_id: int):
    user = _get_user_or_404(user_id)
    if User.query.count() <= 1:
        flash("You can't delete the last remaining account.", "error")
        return redirect(url_for("admin.users"))

    username = user.username
    for post in Post.query.filter_by(author_id=user.id).all():
        db.session.delete(post)
    db.session.flush()
    Comment.query.filter_by(author_id=user.id).delete(synchronize_session=False)
    db.session.delete(user)
    db.session.commit()
    _cleanup_orphan_tags()
    flash(f"Account @{username} and all of their content were deleted.", "success")
    return redirect(url_for("admin.users"))
