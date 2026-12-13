#!/usr/bin/env python3
"""
One-off cleanup for items saved before captures existed:
- fills items.url_key
- merges rows that share a URL (old carousels were saved as one row per image):
  the oldest row stays, the other rows' files move into its meta_info.gallery,
  the other rows are soft-deleted with storage keys cleared (so purge never removes the moved files)
  and get a 'deleted' event with {"merged_into": <id>}.

Usage:
    .venv/bin/python scripts/regroup_items.py            # dry run
    .venv/bin/python scripts/regroup_items.py --apply
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from loguru import logger
from sqlalchemy import select

from app.capture.urls import normalize_url
from app.db.base import AsyncSessionLocal
from app.db.models import Item
from app.db.repository import Repository


def _file_entry(item: Item) -> dict:
    meta = item.meta_info or {}
    return {
        "key": item.storage_key,
        "thumb_key": item.thumb_key,
        "kind": meta.get("media_kind") or ("video" if (item.mime_type or "").startswith("video/") else "photo"),
        "mime": item.mime_type,
        "size": item.file_size,
        "width": meta.get("width"),
        "height": meta.get("height"),
        "duration": meta.get("duration"),
    }


async def run(apply: bool) -> None:
    async with AsyncSessionLocal() as session:
        repo = Repository(session)
        items = (
            await session.execute(select(Item).where(Item.deleted_at.is_(None)).order_by(Item.created_at.asc()))
        ).scalars().all()

        groups: dict[str, list[Item]] = defaultdict(list)
        for it in items:
            key = normalize_url(it.source_url)
            it.url_key = key
            if key:
                groups[key].append(it)

        merged_rows = 0
        for key, group in groups.items():
            if len(group) < 2:
                continue
            primary, rest = group[0], group[1:]
            meta = dict(primary.meta_info or {})
            gallery = list(meta.get("gallery") or ([_file_entry(primary)] if primary.storage_key else []))
            for other in rest:
                if other.storage_key:
                    gallery.append(_file_entry(other))
                primary.file_size = (primary.file_size or 0) + (other.file_size or 0)
                if not primary.description and other.description:
                    primary.description = other.description
            meta["gallery"] = gallery
            meta.setdefault("media_kind", gallery[0]["kind"] if gallery else None)
            primary.meta_info = meta
            if not primary.storage_key and gallery:
                primary.storage_key = gallery[0]["key"]
                primary.thumb_key = gallery[0]["thumb_key"]

            now = datetime.now(timezone.utc)
            for other in rest:
                other_meta = dict(other.meta_info or {})
                other_meta["merged_into"] = primary.id
                other.meta_info = other_meta
                other.storage_key = None
                other.thumb_key = None
                other.deleted_at = now
                await repo.record_event(
                    item_id=other.id, action="deleted", source="sync", payload={"merged_into": primary.id}
                )
                merged_rows += 1
            await repo.record_event(
                item_id=primary.id, action="updated", source="sync",
                payload={"merged": [o.id for o in rest], "gallery_size": len(gallery)},
            )
            logger.info(f"{len(group)}x {key[:70]} -> {primary.id} ({len(gallery)} files)")

        remaining = len(items) - merged_rows
        logger.info(f"Items: {len(items)} -> {remaining} (merged {merged_rows} rows)")
        if apply:
            await session.commit()
            logger.info("Applied.")
        else:
            await session.rollback()
            logger.info("Dry run, nothing written. Use --apply.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(run(parser.parse_args().apply))


if __name__ == "__main__":
    main()
