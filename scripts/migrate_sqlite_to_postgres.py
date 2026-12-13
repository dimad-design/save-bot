#!/usr/bin/env python3
"""
Migrate all data from local SQLite (data/library.db) into Neon PostgreSQL (DATABASE_URL).

- Copies users, collections, tags, items, item_collections, item_tags idempotently (upsert / skip existing).
- Creates an append-only 'added' event in `events` for every migrated item with its original `created_at`.
- Verifies final row counts and checks a sample R2 presigned URL if S3 storage is configured.

Usage:
    .venv/bin/python scripts/migrate_sqlite_to_postgres.py --sqlite data/library.db
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.db.base import normalize_async_database_url
from app.db.models import (
    Collection,
    Event,
    Item,
    Tag,
    User,
    item_collections,
    item_tags,
)
from app.storage import get_storage_provider


def parse_dt(value) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_json(value):
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except Exception:
        return None


async def migrate(sqlite_path: Path, target_url: str, check_r2: bool = True) -> None:
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite database not found: {sqlite_path}")
    if "sqlite" in target_url:
        raise ValueError("Target DATABASE_URL must be a PostgreSQL URL, not SQLite.")

    src = sqlite3.connect(str(sqlite_path))
    src.row_factory = sqlite3.Row

    url, connect_args = normalize_async_database_url(target_url)
    engine = create_async_engine(url, connect_args=connect_args, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with session_factory() as session:
        # 1. Users
        src_users = src.execute("SELECT * FROM users").fetchall()
        for row in src_users:
            existing = (await session.execute(select(User).where(User.id == row["id"]))).scalar_one_or_none()
            if existing is None:
                session.add(
                    User(
                        id=row["id"],
                        telegram_id=row["telegram_id"],
                        username=row["username"],
                        first_name=row["first_name"],
                        last_name=row["last_name"],
                        linked_account_id=row["linked_account_id"],
                        created_at=parse_dt(row["created_at"]),
                    )
                )
        await session.flush()

        # 2. Collections
        src_cols = src.execute("SELECT * FROM collections").fetchall()
        for row in src_cols:
            existing = (
                await session.execute(select(Collection).where(Collection.id == row["id"]))
            ).scalar_one_or_none()
            if existing is None:
                session.add(
                    Collection(
                        id=row["id"],
                        user_id=row["user_id"],
                        name=row["name"],
                        description=row["description"],
                        cover_item_id=row["cover_item_id"],
                        created_at=parse_dt(row["created_at"]),
                    )
                )
        await session.flush()

        # 3. Tags
        src_tags = src.execute("SELECT * FROM tags").fetchall()
        tag_name_by_id = {}
        for row in src_tags:
            tag_name_by_id[row["id"]] = row["name"]
            existing = (await session.execute(select(Tag).where(Tag.id == row["id"]))).scalar_one_or_none()
            if existing is None:
                session.add(
                    Tag(
                        id=row["id"],
                        user_id=row["user_id"],
                        name=row["name"],
                    )
                )
        await session.flush()

        # Preload item -> tag names mapping for tags_text
        src_item_tags = src.execute("SELECT * FROM item_tags").fetchall()
        tags_for_item: dict[str, list[str]] = {}
        for row in src_item_tags:
            tname = tag_name_by_id.get(row["tag_id"])
            if tname:
                tags_for_item.setdefault(row["item_id"], []).append(tname)

        # 4. Items + initial 'added' events
        src_items = src.execute("SELECT * FROM items").fetchall()
        inserted_items = 0
        for row in src_items:
            existing = (await session.execute(select(Item).where(Item.id == row["id"]))).scalar_one_or_none()
            if existing is None:
                created_at = parse_dt(row["created_at"])
                item_tag_list = tags_for_item.get(row["id"], [])
                session.add(
                    Item(
                        id=row["id"],
                        user_id=row["user_id"],
                        title=row["title"],
                        description=row["description"],
                        item_type=row["item_type"] or "inspiration",
                        storage_key=row["storage_key"],
                        thumb_key=row["thumb_key"],
                        source_url=row["source_url"],
                        source_platform=row["source_platform"] or "direct",
                        file_size=row["file_size"] or 0,
                        mime_type=row["mime_type"] or "application/octet-stream",
                        meta_info=parse_json(row["meta_info"]),
                        tags_text=" ".join(item_tag_list) if item_tag_list else None,
                        status=row["status"] or "stored",
                        created_at=created_at,
                    )
                )
                session.add(
                    Event(
                        id=str(uuid.uuid4()),
                        item_id=row["id"],
                        action="added",
                        source="sync",
                        payload={
                            "migrated_from": "sqlite",
                            "title": row["title"],
                            "source_url": row["source_url"],
                            "source_platform": row["source_platform"],
                        },
                        created_at=created_at,
                    )
                )
                inserted_items += 1
        await session.flush()

        # 5. item_collections
        src_ic = src.execute("SELECT * FROM item_collections").fetchall()
        for row in src_ic:
            exists = (
                await session.execute(
                    select(item_collections).where(
                        item_collections.c.item_id == row["item_id"],
                        item_collections.c.collection_id == row["collection_id"],
                    )
                )
            ).first()
            if not exists:
                await session.execute(
                    item_collections.insert().values(
                        item_id=row["item_id"],
                        collection_id=row["collection_id"],
                        added_at=parse_dt(row["added_at"]),
                    )
                )

        # 6. item_tags
        for row in src_item_tags:
            exists = (
                await session.execute(
                    select(item_tags).where(
                        item_tags.c.item_id == row["item_id"],
                        item_tags.c.tag_id == row["tag_id"],
                    )
                )
            ).first()
            if not exists:
                await session.execute(
                    item_tags.insert().values(
                        item_id=row["item_id"],
                        tag_id=row["tag_id"],
                        confidence=row["confidence"] if row["confidence"] is not None else 1.0,
                    )
                )

        await session.commit()

        # Verify counts
        pg_users = (await session.execute(select(func.count(User.id)))).scalar() or 0
        pg_items = (await session.execute(select(func.count(Item.id)))).scalar() or 0
        pg_events = (await session.execute(select(func.count(Event.id)))).scalar() or 0
        logger.info(
            f"Migration complete! Inserted {inserted_items} new items. "
            f"Totals in Postgres: users={pg_users} (sqlite={len(src_users)}), "
            f"items={pg_items} (sqlite={len(src_items)}), events={pg_events}."
        )

        if check_r2 and pg_items > 0 and settings.STORAGE_BACKEND == "s3":
            sample = (await session.execute(select(Item).limit(1))).scalar_one_or_none()
            if sample:
                storage = get_storage_provider()
                presigned = await storage.get_url(sample.storage_key, expires_in=300)
                logger.info(f"Sample R2 presigned URL generated for item {sample.id}: {bool(presigned)}")

    await engine.dispose()
    src.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate save-bot SQLite DB to PostgreSQL (Neon).")
    parser.add_argument("--sqlite", default="data/library.db", help="Path to source SQLite database")
    parser.add_argument("--target", default=settings.DATABASE_URL, help="Target PostgreSQL DATABASE_URL")
    parser.add_argument("--no-r2-check", action="store_true", help="Skip R2 presigned URL check")
    args = parser.parse_args()
    asyncio.run(migrate(Path(args.sqlite), args.target, check_r2=not args.no_r2_check))


if __name__ == "__main__":
    main()
