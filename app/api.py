"""RESTful JSON API for posts, comments, activity and live stats."""

from __future__ import annotations

from functools import wraps

from flask import Blueprint, jsonify, request
from flask_login import current_user
from sqlalchemy import false, func, or_
from sqlalchemy.exc import IntegrityError

from .extensions import db
from .models import Comment, Post, Tag, iso_utc, utcnow
from .utils import (
    clean_tag_pairs,
    get_public_stats,
    is_safe_image_url,
    make_excerpt,
    render_markdown,
    resolve_tags,
    unique_post_slug,
)

api_bp = Blueprint("api", __name__, url_prefix="/api")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def api_error(message: str, status: int = 400, errors: dict | None = None):
    payload: dict = {"error": message}
    if errors:
        payload["errors"] = errors
    response = jsonify(payload)
    response.status_code = status
    return response


def api_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return api_error("Authentication required. Log in and try again.", 401)
        return view(*args, **kwargs)

    return wrapped


def _json_object() -> tuple[dict | None, tuple | None]:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, api_error("Send a valid JSON object in the request body.", 400)
    return data, None


def _find_post(slug: str) -> Post | None:
    return Post.query.filter_by(slug=slug).first()


def _can_view(post: Post) -> bool:
    return bool(
        post.published
        or (current_user.is_authenticated and current_user.id == post.author_id)
    )


def _is_owner(post: Post) -> bool:
    return bool(current_user.is_authenticated and current_user.id == post.author_id)


def _validate_post_payload(
    data: dict, existing: Post | None = None, partial: bool = False
) -> tuple[dict | None, list[tuple[str, str]] | None, bool, dict]:
    """Validate a create/patch payload.

    Returns ``(fields, tag_pairs, tags_provided, errors)``. No database writes
    happen here, so callers can validate before touching the session.
    """

    errors: dict[str, str] = {}
    fields: dict = {}
    content_for_excerpt = existing.content if existing is not None else ""

    if not partial or "title" in data:
        raw = data.get("title")
        title = " ".join(raw.split()) if isinstance(raw, str) else ""
        if len(title) < 3 or len(title) > 140:
            errors["title"] = "Title must be 3–140 characters."
        else:
            fields["title"] = title

    if not partial or "content" in data:
        raw = data.get("content")
        content = (
            raw.replace("\r\n", "\n").replace("\r", "\n").strip()
            if isinstance(raw, str)
            else ""
        )
        if len(content) < 20:
            errors["content"] = "Write at least 20 characters of content."
        elif len(content) > 30000:
            errors["content"] = "Content must be 30,000 characters or fewer."
        else:
            fields["content"] = content
            content_for_excerpt = content

    if not partial or "excerpt" in data:
        raw = data.get("excerpt")
        if raw is None:
            raw = ""
        excerpt = " ".join(raw.split()) if isinstance(raw, str) else None
        if excerpt is None:
            errors["excerpt"] = "Excerpt must be text."
        elif len(excerpt) > 280:
            errors["excerpt"] = "Excerpt must be 280 characters or fewer."
        else:
            fields["excerpt"] = excerpt

    if not partial or "cover_image" in data:
        raw = data.get("cover_image")
        if raw is None:
            raw = ""
        if not isinstance(raw, str):
            errors["cover_image"] = "Cover image must be an http(s) URL or a /static/ path."
        else:
            cover = raw.strip()
            if cover and not is_safe_image_url(cover):
                errors["cover_image"] = "Use an http(s) URL or a /static/ image path."
            else:
                fields["cover_image"] = cover or None

    if "published" in data:
        if not isinstance(data["published"], bool):
            errors["published"] = "Published must be true or false."
        else:
            fields["published"] = data["published"]
    elif not partial:
        fields["published"] = True

    tags_provided = (not partial) or ("tags" in data)
    tag_pairs: list[tuple[str, str]] | None = None
    if tags_provided:
        tag_pairs, tag_error = clean_tag_pairs(data.get("tags", []))
        if tag_error:
            errors["tags"] = tag_error

    if errors:
        return None, None, tags_provided, errors

    if partial and not fields and not tags_provided:
        return None, None, False, {"form": "No valid fields to update."}

    if not partial:
        if not fields.get("excerpt"):
            fields["excerpt"] = make_excerpt(fields["content"])
    elif "excerpt" in fields and not fields["excerpt"]:
        fields["excerpt"] = make_excerpt(content_for_excerpt)

    return fields, tag_pairs, tags_provided, {}


# ---------------------------------------------------------------------------
# Posts
# ---------------------------------------------------------------------------


@api_bp.get("/posts")
def list_posts():
    page = max(1, request.args.get("page", 1, type=int) or 1)
    per_page = request.args.get("per_page", 6, type=int) or 6
    per_page = max(1, min(per_page, 12))
    query = (request.args.get("q") or "").strip()[:80]
    tag_slug = (request.args.get("tag") or "").strip().lower()[:64]

    stmt = Post.query.filter(Post.published.is_(True))

    if query:
        like = f"%{query}%"
        stmt = stmt.filter(
            or_(
                Post.title.ilike(like),
                Post.excerpt.ilike(like),
                Post.content.ilike(like),
            )
        )

    if tag_slug:
        tag = Tag.query.filter_by(slug=tag_slug).first()
        if tag is None:
            stmt = stmt.filter(false())
        else:
            stmt = stmt.filter(Post.tags.any(Tag.id == tag.id))

    pagination = stmt.order_by(Post.created_at.desc(), Post.id.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    return jsonify(
        items=[post.to_dict(include_content=False) for post in pagination.items],
        page=pagination.page,
        pages=pagination.pages,
        per_page=per_page,
        total=pagination.total,
        has_next=pagination.has_next,
        has_prev=pagination.has_prev,
    )


@api_bp.get("/posts/mine")
@api_login_required
def my_posts():
    posts = (
        Post.query.filter_by(author_id=current_user.id)
        .order_by(Post.updated_at.desc(), Post.id.desc())
        .all()
    )
    return jsonify(items=[post.to_dict(include_content=False) for post in posts])


@api_bp.post("/posts")
@api_login_required
def create_post():
    data, error_response = _json_object()
    if error_response:
        return error_response

    fields, tag_pairs, _, errors = _validate_post_payload(data, partial=False)
    if errors:
        return api_error("Please fix the highlighted fields.", 400, errors)

    post = Post(
        title=fields["title"],
        slug=unique_post_slug(fields["title"]),
        excerpt=fields["excerpt"],
        content=fields["content"],
        cover_image=fields["cover_image"],
        published=fields["published"],
        author=current_user,
    )
    post.tags = []
    db.session.add(post)
    post.tags = resolve_tags(tag_pairs or [])
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return api_error("A post with that title was just created. Please try again.", 409)

    return jsonify(post=post.to_dict()), 201


@api_bp.get("/posts/<slug>")
def get_post(slug: str):
    post = _find_post(slug)
    if post is None or not _can_view(post):
        return api_error("Post not found.", 404)
    return jsonify(post=post.to_dict())


@api_bp.patch("/posts/<slug>")
@api_login_required
def update_post(slug: str):
    post = _find_post(slug)
    if post is None:
        return api_error("Post not found.", 404)
    if not _is_owner(post):
        return api_error("Only the author can edit this post.", 403)

    data, error_response = _json_object()
    if error_response:
        return error_response

    fields, tag_pairs, tags_provided, errors = _validate_post_payload(
        data, existing=post, partial=True
    )
    if errors:
        return api_error("Please fix the highlighted fields.", 400, errors)

    for key, value in fields.items():
        setattr(post, key, value)
    if tags_provided and tag_pairs is not None:
        post.tags = resolve_tags(tag_pairs)
    post.updated_at = utcnow()

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return api_error("Could not save that update. Please try again.", 409)

    return jsonify(post=post.to_dict())


@api_bp.delete("/posts/<slug>")
@api_login_required
def delete_post(slug: str):
    post = _find_post(slug)
    if post is None:
        return api_error("Post not found.", 404)
    if not _is_owner(post):
        return api_error("Only the author can delete this post.", 403)

    db.session.delete(post)
    db.session.commit()
    return jsonify(ok=True, message="Post deleted.")


# ---------------------------------------------------------------------------
# Comments
# ---------------------------------------------------------------------------


def _validate_comment_body(data: dict) -> tuple[str | None, str | None]:
    raw = data.get("body")
    body = raw.strip() if isinstance(raw, str) else ""
    if not body:
        return None, "Comment can't be empty."
    if len(body) > 2000:
        return None, "Comment must be 2,000 characters or fewer."
    return body, None


@api_bp.get("/posts/<slug>/comments")
def list_comments(slug: str):
    post = _find_post(slug)
    if post is None or not _can_view(post):
        return api_error("Post not found.", 404)

    comments = (
        Comment.query.filter_by(post_id=post.id)
        .order_by(Comment.created_at.asc(), Comment.id.asc())
        .all()
    )
    return jsonify(items=[comment.to_dict() for comment in comments], total=len(comments))


@api_bp.post("/posts/<slug>/comments")
@api_login_required
def create_comment(slug: str):
    post = _find_post(slug)
    if post is None:
        return api_error("Post not found.", 404)
    if not post.published:
        if _is_owner(post):
            return api_error("Comments open once this draft is published.", 400)
        return api_error("Post not found.", 404)

    data, error_response = _json_object()
    if error_response:
        return error_response

    body, error = _validate_comment_body(data)
    if error:
        return api_error(error, 400, {"body": error})

    comment = Comment(body=body, post=post, author=current_user)
    db.session.add(comment)
    db.session.commit()
    return jsonify(comment=comment.to_dict()), 201


@api_bp.patch("/comments/<int:comment_id>")
@api_login_required
def update_comment(comment_id: int):
    comment = db.session.get(Comment, comment_id)
    if comment is None:
        return api_error("Comment not found.", 404)
    if comment.author_id != current_user.id:
        return api_error("You can only edit your own comments.", 403)

    data, error_response = _json_object()
    if error_response:
        return error_response

    body, error = _validate_comment_body(data)
    if error:
        return api_error(error, 400, {"body": error})

    comment.body = body
    comment.edited = True
    comment.updated_at = utcnow()
    db.session.commit()
    return jsonify(comment=comment.to_dict())


@api_bp.delete("/comments/<int:comment_id>")
@api_login_required
def delete_comment(comment_id: int):
    comment = db.session.get(Comment, comment_id)
    if comment is None:
        return api_error("Comment not found.", 404)
    if comment.author_id != current_user.id:
        return api_error("You can only delete your own comments.", 403)

    db.session.delete(comment)
    db.session.commit()
    return jsonify(ok=True, message="Comment deleted.")


# ---------------------------------------------------------------------------
# Live network data
# ---------------------------------------------------------------------------


@api_bp.get("/activity")
def activity():
    limit = request.args.get("limit", 8, type=int) or 8
    limit = max(1, min(limit, 12))

    recent_posts = (
        Post.query.filter(Post.published.is_(True))
        .order_by(Post.created_at.desc(), Post.id.desc())
        .limit(limit)
        .all()
    )
    recent_comments = (
        Comment.query.join(Post, Comment.post_id == Post.id)
        .filter(Post.published.is_(True))
        .order_by(Comment.created_at.desc(), Comment.id.desc())
        .limit(limit)
        .all()
    )

    events: list[tuple] = []
    for post in recent_posts:
        events.append(
            (
                post.created_at,
                1,
                {
                    "id": f"post-{post.id}",
                    "type": "post",
                    "actor": post.author.to_dict(),
                    "message": "published a new post",
                    "target": post.title,
                    "slug": post.slug,
                    "timestamp": iso_utc(post.created_at),
                },
            )
        )
    for comment in recent_comments:
        snippet = " ".join(comment.body.split())
        if len(snippet) > 96:
            snippet = snippet[:93].rstrip() + "…"
        events.append(
            (
                comment.created_at,
                0,
                {
                    "id": f"comment-{comment.id}",
                    "type": "comment",
                    "actor": comment.author.to_dict(),
                    "message": "joined the discussion on",
                    "target": comment.post.title,
                    "slug": comment.post.slug,
                    "snippet": snippet,
                    "timestamp": iso_utc(comment.created_at),
                },
            )
        )

    events.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return jsonify(
        items=[event[2] for event in events[:limit]],
        generated_at=iso_utc(utcnow()),
    )


@api_bp.get("/stats")
def stats():
    return jsonify(get_public_stats())


@api_bp.post("/markdown")
@api_login_required
def markdown_preview():
    data, error_response = _json_object()
    if error_response:
        return error_response

    content = data.get("content", "")
    if not isinstance(content, str):
        return api_error("Content must be text.", 400)
    if len(content) > 30000:
        return api_error("Content must be 30,000 characters or fewer.", 400)
    return jsonify(html=render_markdown(content))
