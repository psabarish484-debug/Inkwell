"""Small, dependency-light helpers shared by blueprints and tests."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlparse

import bleach
import markdown as md_lib

from .extensions import db
from .models import Comment, Post, Tag, User, iso_utc, utcnow

# ---------------------------------------------------------------------------
# Text / slug helpers
# ---------------------------------------------------------------------------


def slugify(value: str, max_length: int = 80, fallback: str = "post") -> str:
    """Turn a title or tag into a URL-friendly slug (Unicode friendly)."""

    value = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    value = re.sub(r"[^\w\s-]", "", value, flags=re.UNICODE)
    value = re.sub(r"[-\s_]+", "-", value, flags=re.UNICODE).strip("-")
    value = value[:max_length].strip("-")
    return value or fallback


def unique_post_slug(title: str, exclude_id: int | None = None) -> str:
    base = slugify(title) or "post"
    candidate = base
    suffix = 2
    while True:
        stmt = Post.query.filter(Post.slug == candidate)
        if exclude_id is not None:
            stmt = stmt.filter(Post.id != exclude_id)
        if stmt.first() is None:
            return candidate
        candidate = f"{base}-{suffix}"
        suffix += 1


def plain_text_from_markdown(text: str) -> str:
    value = text or ""
    value = re.sub(r"```.*?```", " ", value, flags=re.S)
    value = re.sub(r"~~~.*?~~~", " ", value, flags=re.S)
    value = re.sub(r"`([^`]*)`", r"\1", value)
    value = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", value)
    value = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"^\s{0,3}(?:#{1,6}|>|[-*+]|\d+\.)\s+", "", value, flags=re.M)
    value = re.sub(r"[*_~`#>|]", "", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def make_excerpt(content: str, length: int = 180) -> str:
    plain = plain_text_from_markdown(content)
    if len(plain) <= length:
        return plain
    cut = plain[:length].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return (cut or plain[:length]) + "…"


# ---------------------------------------------------------------------------
# Safe Markdown rendering
# ---------------------------------------------------------------------------

_ALLOWED_TAGS = set(bleach.sanitizer.ALLOWED_TAGS) | {
    "p",
    "pre",
    "code",
    "span",
    "div",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "img",
    "hr",
    "br",
    "del",
    "ins",
    "sup",
    "sub",
    "table",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "th",
    "td",
    "figure",
    "figcaption",
}

_ALLOWED_ATTRS_BY_TAG = {
    "a": {"href", "title", "rel", "target"},
    "img": {"src", "alt", "title", "loading"},
    "code": {"class"},
    "pre": {"class"},
    "span": {"class"},
    "div": {"class"},
    "th": {"align", "scope"},
    "td": {"align"},
    "ol": {"start"},
    "h1": {"id"},
    "h2": {"id"},
    "h3": {"id"},
    "h4": {"id"},
    "h5": {"id"},
    "h6": {"id"},
}


def _allow_attribute(tag: str, name: str, value: str) -> bool:
    return name in _ALLOWED_ATTRS_BY_TAG.get(tag, set())


def _sanitize(html: str) -> str:
    return bleach.clean(
        html,
        tags=_ALLOWED_TAGS,
        attributes=_allow_attribute,
        protocols={"http", "https", "mailto"},
        strip=True,
    )


def render_markdown(content: str, with_toc: bool = False):
    """Convert Markdown to HTML with syntax highlighting and a strict allowlist.

    Returns sanitized HTML. When ``with_toc=True`` returns ``(html, toc_html)``.
    """

    converter = md_lib.Markdown(
        extensions=["extra", "codehilite", "toc", "sane_lists"],
        extension_configs={
            "codehilite": {
                "css_class": "highlight",
                "guess_lang": False,
                "linenums": False,
            },
            "toc": {"permalink": False, "toc_depth": "2-3"},
        },
        output_format="html5",
    )
    raw_html = converter.convert(content or "")
    safe_html = _sanitize(raw_html)
    # Wide tables scroll inside their own wrapper instead of breaking the layout.
    safe_html = safe_html.replace("<table>", '<div class="table-scroll"><table>').replace(
        "</table>", "</table></div>"
    )
    if not with_toc:
        return safe_html
    toc_html = _sanitize(getattr(converter, "toc", "") or "")
    return safe_html, toc_html


# ---------------------------------------------------------------------------
# Tags
# ---------------------------------------------------------------------------

MAX_TAGS_PER_POST = 5


def clean_tag_pairs(raw) -> tuple[list[tuple[str, str]] | None, str | None]:
    """Validate raw tag input and return ``[(display_name, slug), ...]``."""

    if raw is None:
        return [], None
    if isinstance(raw, str):
        parts = raw.split(",")
    elif isinstance(raw, list):
        if not all(isinstance(item, str) for item in raw):
            return None, "Tags must be text."
        parts = raw
    else:
        return None, "Tags must be a list or comma-separated text."

    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for part in parts:
        name = " ".join(part.strip().split()).lstrip("#")
        if not name:
            continue
        if len(name) > 24:
            return None, "Each tag must be 24 characters or fewer."
        slug = slugify(name, max_length=40, fallback="")
        if not slug:
            return None, f"Tag “{name}” is not valid."
        if slug in seen:
            continue
        seen.add(slug)
        pairs.append((name, slug))
    if len(pairs) > MAX_TAGS_PER_POST:
        return None, f"Use at most {MAX_TAGS_PER_POST} tags per post."
    return pairs, None


def resolve_tags(pairs: list[tuple[str, str]]) -> list[Tag]:
    """Find or create Tag rows for already-validated ``(name, slug)`` pairs."""

    tags: list[Tag] = []
    for name, slug in pairs:
        tag = Tag.query.filter_by(slug=slug).first()
        if tag is None:
            tag = Tag(name=name[:48], slug=slug)
            db.session.add(tag)
        tags.append(tag)
    return tags


# ---------------------------------------------------------------------------
# URL safety
# ---------------------------------------------------------------------------


def is_safe_image_url(value: str) -> bool:
    if not isinstance(value, str):
        return False
    candidate = value.strip()
    if not candidate or len(candidate) > 500:
        return False
    if candidate.startswith("/static/"):
        return ".." not in candidate and "\\" not in candidate
    parsed = urlparse(candidate)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def is_safe_redirect(target: str | None) -> bool:
    """Only allow same-site relative redirects to prevent open redirects."""

    if not target:
        return False
    return target.startswith("/") and not target.startswith("//") and "\\" not in target


def safe_next_url(target: str | None, fallback: str) -> str:
    return target if target and is_safe_redirect(target) else fallback


# ---------------------------------------------------------------------------
# Public stats
# ---------------------------------------------------------------------------


def get_public_stats() -> dict:
    published_posts = Post.query.filter_by(published=True)
    post_count = published_posts.count()
    comment_count = (
        Comment.query.join(Post, Comment.post_id == Post.id)
        .filter(Post.published.is_(True))
        .count()
    )
    writer_count = User.query.count()
    views = (
        db.session.query(db.func.coalesce(db.func.sum(Post.views), 0))
        .filter(Post.published.is_(True))
        .scalar()
        or 0
    )
    return {
        "posts": post_count,
        "comments": comment_count,
        "writers": writer_count,
        "views": int(views),
        "tags": Tag.query.count(),
        "generated_at": iso_utc(utcnow()),
    }
