import os
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.engine import URL

db = SQLAlchemy()


class PostModel(db.Model):
    __tablename__ = "posts"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid4()))
    author_id = db.Column(db.String(50), nullable=False, index=True)
    clan_emoji = db.Column(db.String(10), nullable=False, index=True)
    content = db.Column(db.Text, nullable=False)
    repost_of_id = db.Column(
        db.String(36), db.ForeignKey("posts.id", ondelete="SET NULL"), nullable=True
    )
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    comments = db.relationship(
        "CommentModel", backref="post", cascade="all, delete-orphan"
    )
    likes = db.relationship("LikeModel", backref="post", cascade="all, delete-orphan")
    bookmarks = db.relationship(
        "BookmarkModel", backref="post", cascade="all, delete-orphan"
    )
    repost_of = db.relationship(
        "PostModel",
        remote_side=[id],
        back_populates="reposts",
        foreign_keys=[repost_of_id],
        uselist=False,
    )
    reposts = db.relationship(
        "PostModel",
        back_populates="repost_of",
        foreign_keys=[repost_of_id],
        passive_deletes=True,
    )


class CommentModel(db.Model):
    __tablename__ = "comments"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid4()))
    post_id = db.Column(
        db.String(36), db.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False
    )
    author_id = db.Column(db.String(50), nullable=False)
    content = db.Column(db.Text, nullable=False)
    likes_count = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    likes = db.relationship(
        "CommentLikeModel", backref="comment", cascade="all, delete-orphan"
    )


class LikeModel(db.Model):
    __tablename__ = "likes"
    __table_args__ = (
        db.UniqueConstraint("post_id", "user_id", name="uq_like_post_user"),
    )

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid4()))
    post_id = db.Column(
        db.String(36), db.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False
    )
    user_id = db.Column(db.String(50), nullable=False)
    clan_emoji = db.Column(db.String(10), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class BookmarkModel(db.Model):
    __tablename__ = "bookmarks"
    __table_args__ = (
        db.UniqueConstraint("post_id", "user_id", name="uq_bookmark_post_user"),
    )

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid4()))
    post_id = db.Column(
        db.String(36), db.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False
    )
    user_id = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class CommentLikeModel(db.Model):
    __tablename__ = "comment_likes"
    __table_args__ = (
        db.UniqueConstraint("comment_id", "user_id", name="uq_comment_like_user"),
    )

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid4()))
    comment_id = db.Column(
        db.String(36),
        db.ForeignKey("comments.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


def database_uri():
    configured_url = os.getenv("DATABASE_URL")
    if configured_url:
        if configured_url.startswith("postgres://"):
            return configured_url.replace("postgres://", "postgresql+psycopg://", 1)
        if configured_url.startswith("postgresql://"):
            return configured_url.replace("postgresql://", "postgresql+psycopg://", 1)
        return configured_url

    if os.getenv("DB_HOST"):
        return URL.create(
            drivername="postgresql+psycopg",
            username=os.getenv("DB_USER", "postgres"),
            password=os.getenv("DB_PASSWORD", ""),
            host=os.getenv("DB_HOST"),
            port=int(os.getenv("DB_PORT", "5432")),
            database=os.getenv("DB_NAME", "content_service_db"),
        )

    default_path = Path(__file__).resolve().with_name("content.sqlite3")
    return f"sqlite:///{default_path.as_posix()}"
