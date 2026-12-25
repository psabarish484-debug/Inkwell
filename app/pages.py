"""Server-rendered pages: home, explore, post detail, editor, dashboard, profile."""

from __future__ import annotations

from sqlalchemy import false, func, or_
from sqlalchemy.exc import SQLAlchemyError

from flask import Blueprint, abort, jsonify, render_template, request, session
from flask_login import current_user, login_required

from .extensions import db
from .models import Comment, Post, Tag, User, post_tags
from .utils import render_markdown

pages_bp = Blueprint("pages", __name__)

POSTS_PER_PAGE = 6


def _trending_tags(limit: int = 10) -> list[dict]:
    rows = (
        db.session.query(Tag, func.count(Post.id).label("post_count"))
        .join(post_tags, Tag.id == post_tags.c.tag_id)
        .join(Post, Post.id == post_tags.c.post_id)
        .filter(Post.published.is_(True))
        .group_by(Tag.id)
        .order_by(func.count(Post.id).desc(), Tag.name.asc())
        .limit(limit)
        .all()
    )
    return [{"tag": tag, "count": count} for tag, count in rows]


@pages_bp.get("/")
def home():
    posts = (
        Post.query.filter(Post.published.is_(True))
        .order_by(Post.created_at.desc(), Post.id.desc())
        .limit(5)
        .all()
    )
    return render_template("index.html", posts=posts, trending_tags=_trending_tags(8))


@pages_bp.get("/explore")
def explore():
    page = max(1, request.args.get("page", 1, type=int) or 1)
    q = (request.args.get("q") or "").strip()[:80]
    tag_slug = (request.args.get("tag") or "").strip().lower()[:64]

    active_tag = Tag.query.filter_by(slug=tag_slug).first() if tag_slug else None

    stmt = Post.query.filter(Post.published.is_(True))
    if q:
        like = f"%{q}%"
        stmt = stmt.filter(
            or_(
                Post.title.ilike(like),
                Post.excerpt.ilike(like),
                Post.content.ilike(like),
            )
        )
    if tag_slug:
        if active_tag is None:
            stmt = stmt.filter(false())
        else:
            stmt = stmt.filter(Post.tags.any(Tag.id == active_tag.id))

    pagination = stmt.order_by(Post.created_at.desc(), Post.id.desc()).paginate(
        page=page, per_page=POSTS_PER_PAGE, error_out=False
    )

    return render_template(
        "explore.html",
        posts=pagination.items,
        pagination=pagination,
        q=q,
        tag_slug=tag_slug,
        active_tag=active_tag,
        tags=_trending_tags(12),
    )


@pages_bp.get("/posts/<slug>")
def post_detail(slug: str):
    post = Post.query.filter_by(slug=slug).first()
    if post is None:
        abort(404)

    is_owner = bool(current_user.is_authenticated and current_user.id == post.author_id)
    if not post.published and not is_owner:
        abort(404)

    if post.published:
        viewed = list(session.get("viewed_posts", []))
        if post.id not in viewed:
            post.views = (post.views or 0) + 1
            viewed.append(post.id)
            session["viewed_posts"] = viewed[-40:]
            db.session.commit()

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
        is_owner=is_owner,
        is_draft_preview=not post.published,
    )


@pages_bp.get("/write")
@login_required
def write():
    return render_template("editor.html", post=None, initial_html="")


@pages_bp.get("/posts/<slug>/edit")
@login_required
def edit_post(slug: str):
    post = Post.query.filter_by(slug=slug).first()
    if post is None:
        abort(404)
    if post.author_id != current_user.id:
        abort(403)

    initial_html = render_markdown(post.content)
    return render_template("editor.html", post=post, initial_html=initial_html)


@pages_bp.get("/dashboard")
@login_required
def dashboard():
    posts = (
        Post.query.filter_by(author_id=current_user.id)
        .order_by(Post.updated_at.desc(), Post.id.desc())
        .all()
    )
    metrics = {
        "total": len(posts),
        "published": sum(1 for post in posts if post.published),
        "drafts": sum(1 for post in posts if not post.published),
        "views": sum((post.views or 0) for post in posts),
        "comments": sum(post.comments_count for post in posts),
    }
    return render_template("dashboard.html", posts=posts, metrics=metrics)


@pages_bp.get("/authors/<username>")
def profile(username: str):
    author = User.query.filter(func.lower(User.username) == username.strip().lower()).first()
    if author is None:
        abort(404)

    posts = (
        Post.query.filter_by(author_id=author.id, published=True)
        .order_by(Post.created_at.desc(), Post.id.desc())
        .all()
    )
    comment_count = (
        Comment.query.join(Post, Comment.post_id == Post.id)
        .filter(Comment.author_id == author.id, Post.published.is_(True))
        .count()
    )
    return render_template(
        "profile.html",
        author=author,
        posts=posts,
        comment_count=comment_count,
        is_own_profile=bool(
            current_user.is_authenticated and current_user.id == author.id
        ),
    )


@pages_bp.get("/healthz")
def healthz():
    try:
        db.session.execute(db.text("SELECT 1"))
        return jsonify(status="ok", database="connected")
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify(status="error", database="unavailable"), 503
