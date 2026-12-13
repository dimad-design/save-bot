from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, List, Optional
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    FetchedValue,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Table,
    Text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.db.base import Base

try:
    from pgvector.sqlalchemy import Vector as PgVector
except ImportError:  # pragma: no cover
    PgVector = None  # type: ignore


# Library shelves (what a resource IS). Order = display order.
SHELVES = (
    "repo",       # code repository that is not a skill or a component
    "skill",      # agent skills, plugins, MCP servers
    "prompt",     # prompt text, often extracted from a post
    "component",  # UI libraries and single UI components
    "resource",   # websites, services, tools
    "media",      # images and videos (references)
    "read",       # articles, posts, threads
)
FIXED_ITEM_TYPES = SHELVES

# Old item_type values -> shelf
LEGACY_TYPE_TO_SHELF = {
    "inspiration": "media",
    "video": "media",
    "photo": "media",
    "gallery": "media",
    "audio": "media",
    "tool": "resource",
    "article": "read",
    "read-later": "read",
    "document": "read",
}


EVENT_ACTIONS = (
    "added",
    "updated",
    "archived",
    "unarchived",
    "deleted",
    "restored",
    "purged",
)

EVENT_SOURCES = ("bot", "web", "sync", "agent")


class EmbeddingType(TypeDecorator):
    """Uses pgvector Vector(dim) on PostgreSQL and JSON on SQLite/other dialects."""

    impl = JSON
    cache_ok = True

    def __init__(self, dim: int = 1024) -> None:
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql" and PgVector is not None:
            return dialect.type_descriptor(PgVector(self.dim))
        return dialect.type_descriptor(JSON())


class TSVectorType(TypeDecorator):
    """Uses PostgreSQL TSVECTOR on PostgreSQL and Text on SQLite."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(TSVECTOR())
        return dialect.type_descriptor(Text())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def generate_uuid() -> str:
    return str(uuid.uuid4())


# Association table for Item <-> Collection (Many-to-Many)
item_collections = Table(
    "item_collections",
    Base.metadata,
    Column("item_id", String(36), ForeignKey("items.id", ondelete="CASCADE"), primary_key=True),
    Column("collection_id", String(36), ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True),
    Column("added_at", DateTime(timezone=True), default=utcnow),
)

# Association table for Item <-> Tag (Many-to-Many)
item_tags = Table(
    "item_tags",
    Base.metadata,
    Column("item_id", String(36), ForeignKey("items.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", String(36), ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
    Column("confidence", Float, default=1.0),
)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    first_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    last_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    linked_account_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    # Relationships
    items: Mapped[List[Item]] = relationship("Item", back_populates="user", cascade="all, delete-orphan")
    collections: Mapped[List[Collection]] = relationship("Collection", back_populates="user", cascade="all, delete-orphan")
    tags: Mapped[List[Tag]] = relationship("Tag", back_populates="user", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<User(id={self.id}, tg={self.telegram_id}, username={self.username})>"


class Collection(Base):
    __tablename__ = "collections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cover_item_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    # Relationships
    user: Mapped[User] = relationship("User", back_populates="collections")
    items: Mapped[List[Item]] = relationship("Item", secondary=item_collections, back_populates="collections")

    def __repr__(self) -> str:
        return f"<Collection(id={self.id}, name={self.name})>"


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)

    # Relationships
    user: Mapped[User] = relationship("User", back_populates="tags")
    items: Mapped[List[Item]] = relationship("Item", secondary=item_tags, back_populates="tags")

    def __repr__(self) -> str:
        return f"<Tag(id={self.id}, name={self.name})>"


class Item(Base):
    __tablename__ = "items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Shelf (see SHELVES)
    item_type: Mapped[str] = mapped_column(String(50), default="resource", index=True)
    # Primary media file in R2; None for link-only resources (repo, prompt, ...)
    storage_key: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    thumb_key: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    source_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True, index=True)
    source_platform: Mapped[str] = mapped_column(String(50), default="direct")
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    mime_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    meta_info: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    tags_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="stored")  # pending, stored, enriched
    # Capture (message) this resource was first extracted from
    capture_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("captures.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Normalized URL used to merge duplicates
    url_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True, index=True)
    # The agent was unsure about the shelf / content: show "Проверить" in the app
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    archived_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    search_tsv: Mapped[Optional[str]] = mapped_column(
        TSVectorType(),
        nullable=True,
        server_default=FetchedValue(),
        server_onupdate=FetchedValue(),
    )
    embedding: Mapped[Optional[List[float]]] = mapped_column(EmbeddingType(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    # Relationships
    user: Mapped[User] = relationship("User", back_populates="items")
    collections: Mapped[List[Collection]] = relationship("Collection", secondary=item_collections, back_populates="items")
    tags: Mapped[List[Tag]] = relationship("Tag", secondary=item_tags, back_populates="items")

    def __repr__(self) -> str:
        return f"<Item(id={self.id}, type={self.item_type}, platform={self.source_platform}, title={self.title})>"


class Capture(Base):
    """One incoming message (link, post, forwarded collection, media) the resources were extracted from."""

    __tablename__ = "captures"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # link | post | collection | media | text
    kind: Mapped[str] = mapped_column(String(32), default="link")
    text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Forwarded-from channel / author name
    source_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    platform: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    chat_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    message_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    media_group_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    # {"counts": {"repo": 2, ...}, "item_ids": [...], "duplicates": [...]}
    result: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    def __repr__(self) -> str:
        return f"<Capture(id={self.id}, kind={self.kind}, url={self.source_url})>"


class Event(Base):
    """Append-only audit journal of everything that enters, changes, or leaves the library."""

    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    item_id: Mapped[Optional[str]] = mapped_column(String(36), index=True, nullable=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    payload: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    def __repr__(self) -> str:
        return f"<Event(id={self.id}, item_id={self.item_id}, action={self.action}, source={self.source})>"


class ProcessedUpdate(Base):
    """Tracks processed Telegram update_ids for idempotent sync runs."""

    __tablename__ = "processed_updates"

    update_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    def __repr__(self) -> str:
        return f"<ProcessedUpdate(update_id={self.update_id})>"
