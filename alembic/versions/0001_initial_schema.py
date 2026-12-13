"""Initial cloud library schema with pgvector, pg_trgm, tsvector, events, and sync tracking.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-13
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.String(255), nullable=True),
        sa.Column("first_name", sa.String(255), nullable=True),
        sa.Column("last_name", sa.String(255), nullable=True),
        sa.Column("linked_account_id", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_users_telegram_id", "users", ["telegram_id"], unique=True)

    op.create_table(
        "collections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("cover_item_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_collections_user_id", "collections", ["user_id"])

    op.create_table(
        "tags",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
    )
    op.create_index("ix_tags_user_id", "tags", ["user_id"])
    op.create_index("uq_tags_user_name", "tags", ["user_id", "name"], unique=True)

    op.create_table(
        "items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(500), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("item_type", sa.String(50), nullable=False, server_default="inspiration"),
        sa.Column("storage_key", sa.String(1000), nullable=False),
        sa.Column("thumb_key", sa.String(1000), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_platform", sa.String(50), nullable=False, server_default="direct"),
        sa.Column("file_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mime_type", sa.String(100), nullable=False, server_default="application/octet-stream"),
        sa.Column("meta_info", sa.JSON(), nullable=True),
        sa.Column("tags_text", sa.Text(), nullable=True),
        sa.Column("status", sa.String(50), nullable=False, server_default="stored"),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_items_user_id", "items", ["user_id"])
    op.create_index("ix_items_item_type", "items", ["item_type"])
    op.create_index("ix_items_source_url", "items", ["source_url"])
    op.create_index("ix_items_archived_at", "items", ["archived_at"])
    op.create_index("ix_items_deleted_at", "items", ["deleted_at"])
    op.create_index("ix_items_created_at", "items", ["created_at"])

    if is_pg:
        # Generated tsvector combining Russian + Simple lexemes across title, summary, tags, URL, and description
        op.execute(
            """
            ALTER TABLE items
            ADD COLUMN search_tsv tsvector GENERATED ALWAYS AS (
                setweight(to_tsvector('russian', coalesce(title, '')), 'A') ||
                setweight(to_tsvector('simple',  coalesce(title, '')), 'A') ||
                setweight(to_tsvector('russian', coalesce(summary, '')), 'B') ||
                setweight(to_tsvector('simple',  coalesce(tags_text, '')), 'B') ||
                setweight(to_tsvector('simple',  coalesce(source_url, '')), 'C') ||
                setweight(to_tsvector('russian', coalesce(description, '')), 'C')
            ) STORED
            """
        )
        op.execute("ALTER TABLE items ADD COLUMN embedding vector(1024)")
        op.execute("CREATE INDEX ix_items_search_tsv ON items USING GIN (search_tsv)")
        op.execute("CREATE INDEX ix_items_title_trgm ON items USING GIN (title gin_trgm_ops)")
        op.execute("CREATE INDEX ix_items_source_url_trgm ON items USING GIN (source_url gin_trgm_ops)")
        op.execute(
            "CREATE INDEX ix_items_embedding_hnsw ON items USING hnsw (embedding vector_cosine_ops)"
        )
    else:
        op.add_column("items", sa.Column("search_tsv", sa.Text(), nullable=True))
        op.add_column("items", sa.Column("embedding", sa.JSON(), nullable=True))

    op.create_table(
        "item_collections",
        sa.Column("item_id", sa.String(36), sa.ForeignKey("items.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("collection_id", sa.String(36), sa.ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=True, server_default=sa.func.now()),
    )

    op.create_table(
        "item_tags",
        sa.Column("item_id", sa.String(36), sa.ForeignKey("items.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tag_id", sa.String(36), sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("confidence", sa.Float(), nullable=True, server_default="1.0"),
    )

    op.create_table(
        "events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("item_id", sa.String(36), nullable=True),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_events_item_id", "events", ["item_id"])
    op.create_index("ix_events_action", "events", ["action"])
    op.create_index("ix_events_source", "events", ["source"])
    op.create_index("ix_events_created_at", "events", ["created_at"])

    op.create_table(
        "processed_updates",
        sa.Column("update_id", sa.BigInteger(), primary_key=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("processed_updates")
    op.drop_table("events")
    op.drop_table("item_tags")
    op.drop_table("item_collections")
    op.drop_table("items")
    op.drop_table("tags")
    op.drop_table("collections")
    op.drop_table("users")
