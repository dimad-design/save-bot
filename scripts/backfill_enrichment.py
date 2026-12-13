#!/usr/bin/env python3
"""
One-time (or resumable) backfill script for existing items:
- Fetches OG/GitHub metadata
- Runs DeepSeek enrichment (title, summary, item_type, 3-5 tags)
- Optionally generates Cloudflare Workers AI (@cf/baai/bge-m3) embeddings

Usage:
    .venv/bin/python scripts/backfill_enrichment.py --limit 10
    .venv/bin/python scripts/backfill_enrichment.py --embeddings-only
    .venv/bin/python scripts/backfill_enrichment.py --llm-only
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from loguru import logger
from sqlalchemy import select

from app.db.base import AsyncSessionLocal
from app.db.models import Item
from app.enrich.service import enrich_item


async def run_backfill(
    limit: int | None = None,
    llm_only: bool = False,
    embeddings_only: bool = False,
    force: bool = False,
) -> None:
    async with AsyncSessionLocal() as session:
        stmt = select(Item).where(Item.deleted_at.is_(None)).order_by(Item.created_at.desc())
        if not force:
            if embeddings_only:
                stmt = stmt.where(Item.embedding.is_(None))
            else:
                stmt = stmt.where(Item.status != "enriched")
        if limit:
            stmt = stmt.limit(limit)

        items = (await session.execute(stmt)).scalars().all()
        logger.info(f"Found {len(items)} items to backfill.")

        for idx, item in enumerate(items, start=1):
            try:
                await enrich_item(
                    session=session,
                    item=item,
                    run_llm=not embeddings_only,
                    run_embedding=not llm_only,
                    record_update_event=True,
                    event_source="sync",
                )
                await session.commit()
                logger.info(
                    f"[{idx}/{len(items)}] Backfilled {item.id}: "
                    f"type={item.item_type}, title={(item.title or '')[:50]!r}"
                )
            except Exception as err:
                await session.rollback()
                logger.error(f"[{idx}/{len(items)}] Failed {item.id}: {err}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill DeepSeek enrichment and/or embeddings.")
    parser.add_argument("--limit", type=int, default=None, help="Max items to process")
    parser.add_argument("--llm-only", action="store_true", help="Skip embeddings, run LLM only")
    parser.add_argument("--embeddings-only", action="store_true", help="Skip LLM, run embeddings only")
    parser.add_argument("--force", action="store_true", help="Re-process already enriched items")
    args = parser.parse_args()
    asyncio.run(
        run_backfill(
            limit=args.limit,
            llm_only=args.llm_only,
            embeddings_only=args.embeddings_only,
            force=args.force,
        )
    )


if __name__ == "__main__":
    main()
