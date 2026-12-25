"""Database models for NEXLOG."""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db


def utcnow() -> datetime:
    """Return a naive UTC timestamp.

    SQLite stores datetimes without timezone information, so the whole app
    works with naive UTC values and adds the trailing ``Z`` at serialization
    time. This keeps local SQLite and production Postgres consistent.
    """

    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso_utc(value: datetime | None) -> str | None:
    """Serialize a naive UTC datetime as an ISO-8601 string with ``Z``."""

    if value is None:
        return None
    return value.replace(microsecond=0).isoformat() + "Z"


post_tags = db.Table(
    "post_tags",
    db.Column(
        "post_id",
        db.Integer,
        db.ForeignKey("posts.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    db.Column(
        "tag_id",
        db.Integer,
        db.ForeignKey("tags.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(32), unique=True, nullable=False, index=True)
    display_name = db.Column(db.String(64), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    bio = db.Column(db.String(280), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    posts = db.relationship("Post", back_populates="author", lazy="select")
    comments = db.relationship("Comment", back_populates="author", lazy="select")

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        if not self.password_hash or not isinstance(password, str):
            return False
        return check_password_hash(self.password_hash, password)

    @property
    def avatar_class(self) -> str:
        return f"avatar--c{(self.id or 0) % 6}"

    @property
    def initials(self) -> str:
        name = (self.display_name or self.username or "?").strip()
        parts = [part for part in re.split(r"\s+", name) if part]
        if len(parts) >= 2:
            return (parts[0][0] + parts[1][0]).upper()
        return name[:2].upper()

    def to_dict(self, include_email: bool = False) -> dict:
        data = {
            "id": self.id,
            "username": self.username,
            "display_name": self.display_name,
            "bio": self.bio,
            "initials": self.initials,
            "avatar_class": self.avatar_class,
            "created_at": iso_utc(self.created_at),
        }
        if include_email:
            data["email"] = self.email
        return data


class Post(db.Model):
    __tablename__ = "posts"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(140), nullable=False)
    slug = db.Column(db.String(190), unique=True, nullable=False, index=True)
    excerpt = db.Column(db.String(280), nullable=False, default="")
    content = db.Column(db.Text, nullable=False)
    cover_image = db.Column(db.String(500), nullable=True)
    published = db.Column(db.Boolean, nullable=False, default=True, index=True)
    views = db.Column(db.Integer, nullable=False, default=0)
    author_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    author = db.relationship("User", back_populates="posts", lazy="joined")
    tags = db.relationship(
        "Tag", secondary=post_tags, back_populates="posts", lazy="selectin"
    )
    comments = db.relationship(
        "Comment",
        back_populates="post",
        cascade="all, delete-orphan",
        order_by="Comment.created_at",
        lazy="selectin",
    )

    @property
    def reading_time(self) -> int:
        words = re.findall(r"\w+", self.content or "", flags=re.UNICODE)
        return max(1, math.ceil(len(words) / 200))

    @property
    def comments_count(self) -> int:
        return len(self.comments)

    @property
    def cover_style(self) -> str:
        return f"cover-art--{(self.id or 0) % 6}"

    def to_dict(self, include_content: bool = True) -> dict:
        data = {
            "id": self.id,
            "title": self.title,
            "slug": self.slug,
            "excerpt": self.excerpt,
            "cover_image": self.cover_image,
            "cover_style": self.cover_style,
            "published": self.published,
            "views": self.views,
            "reading_time": self.reading_time,
            "comments_count": self.comments_count,
            "tags": [tag.name for tag in self.tags],
            "tags_detail": [{"name": tag.name, "slug": tag.slug} for tag in self.tags],
            "author": self.author.to_dict() if self.author else None,
            "created_at": iso_utc(self.created_at),
            "updated_at": iso_utc(self.updated_at),
        }
        if include_content:
            data["content"] = self.content
        return data


class Tag(db.Model):
    __tablename__ = "tags"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(48), nullable=False)
    slug = db.Column(db.String(64), unique=True, nullable=False, index=True)

    posts = db.relationship("Post", secondary=post_tags, back_populates="tags")


class Comment(db.Model):
    __tablename__ = "comments"

    id = db.Column(db.Integer, primary_key=True)
    body = db.Column(db.Text, nullable=False)
    post_id = db.Column(
        db.Integer, db.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    edited = db.Column(db.Boolean, nullable=False, default=False)

    post = db.relationship("Post", back_populates="comments")
    author = db.relationship("User", back_populates="comments", lazy="joined")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "body": self.body,
            "post_id": self.post_id,
            "author": self.author.to_dict() if self.author else None,
            "created_at": iso_utc(self.created_at),
            "updated_at": iso_utc(self.updated_at),
            "edited": self.edited,
        }
