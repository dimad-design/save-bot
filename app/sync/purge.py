from __future__ import annotations

from datetime import datetime, timedelta, timezone
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.repository import Repository
from app.storage import get_storage_provider
from app.storage.base import StorageProvider


async def purge_expired_deleted_items(
    session: AsyncSession,
    storage: StorageProvider | None = None,
    retention_days: int | None = None,
) -> int:
    """
    Physically delete R2/storage objects for items soft-deleted more than `retention_days` ago.
    Keeps the DB item record (URL, title, metadata) intact, marks `meta_info["media_purged"] = True`,
    and appends a 'purged' event to `events`.
    """
    days = retention_days if retention_days is not None else settings.PURGE_AFTER_DAYS
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    repo = Repository(session)
    due_items = await repo.get_items_due_for_purge(cutoff)

    if not due_items:
        return 0

    provider = storage or get_storage_provider()
    purged_count = 0

    for item in due_items:
        deleted_keys = []
        if item.storage_key:
            try:
                if await provider.delete(item.storage_key):
                    deleted_keys.append(item.storage_key)
            except Exception as err:
                logger.warning(f"Failed to purge storage_key {item.storage_key} for item {item.id}: {err}")

        if item.thumb_key:
            try:
                if await provider.delete(item.thumb_key):
                    deleted_keys.append(item.thumb_key)
            except Exception as err:
                logger.warning(f"Failed to purge thumb_key {item.thumb_key} for item {item.id}: {err}")

        meta = dict(item.meta_info or {})
        meta["media_purged"] = True
        meta["media_purged_at"] = datetime.now(timezone.utc).isoformat()
        item.meta_info = meta
        await session.flush()

        await repo.record_event(
            item_id=item.id,
            action="purged",
            source="sync",
            payload={
                "deleted_keys": deleted_keys,
                "title": item.title,
                "source_url": item.source_url,
            },
        )
        purged_count += 1

    await session.commit()
    logger.info(f"Purged media for {purged_count} expired soft-deleted items (cutoff={cutoff.isoformat()}).")
    return purged_count
