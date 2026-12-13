"""Captures (incoming messages), shelves instead of old item types, dedup key.

Revision ID: 0002_captures_and_shelves
Revises: 0001_initial_schema
Create Date: 2026-12-13
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_captures_and_shelves"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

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


def upgrade() -> None:
    op.create_table(
        "captures",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False, server_default="link"),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_name", sa.String(255), nullable=True),
        sa.Column("platform", sa.String(50), nullable=True),
        sa.Column("chat_id", sa.BigInteger(), nullable=True),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.Column("media_group_id", sa.String(64), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_captures_user_id", "captures", ["user_id"])
    op.create_index("ix_captures_created_at", "captures", ["created_at"])
    op.create_index("ix_captures_media_group_id", "captures", ["media_group_id"])

    with op.batch_alter_table("items") as batch:
        batch.alter_column("storage_key", existing_type=sa.String(1000), nullable=True)
        batch.add_column(sa.Column("capture_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("url_key", sa.Text(), nullable=True))
        batch.add_column(
            sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.create_foreign_key(
            "fk_items_capture_id", "captures", ["capture_id"], ["id"], ondelete="SET NULL"
        )
    op.create_index("ix_items_capture_id", "items", ["capture_id"])
    op.create_index("ix_items_url_key", "items", ["url_key"])

    for old, new in LEGACY_TYPE_TO_SHELF.items():
        op.execute(
            sa.text("UPDATE items SET item_type = :new WHERE item_type = :old").bindparams(new=new, old=old)
        )


def downgrade() -> None:
    op.drop_index("ix_items_url_key", table_name="items")
    op.drop_index("ix_items_capture_id", table_name="items")
    with op.batch_alter_table("items") as batch:
        batch.drop_constraint("fk_items_capture_id", type_="foreignkey")
        batch.drop_column("needs_review")
        batch.drop_column("url_key")
        batch.drop_column("capture_id")
    op.drop_index("ix_captures_media_group_id", table_name="captures")
    op.drop_index("ix_captures_created_at", table_name="captures")
    op.drop_index("ix_captures_user_id", table_name="captures")
    op.drop_table("captures")
