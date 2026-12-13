from __future__ import annotations

from typing import Any, List
import httpx
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import Update
from loguru import logger

from app.bot import create_dispatcher
from app.config import settings
from app.db.base import AsyncSessionLocal, init_db
from app.db.repository import Repository
from app.sync.purge import purge_expired_deleted_items


class WorkerQueueClient:
    """HTTP client for Cloudflare Worker webhook trap (/pending and /ack)."""

    def __init__(self, base_url: str, auth_token: str, timeout: float = 20.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.auth_token = auth_token
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.auth_token}",
            "Accept": "application/json",
        }

    async def fetch_pending(self, limit: int = 50) -> List[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(
                f"{self.base_url}/pending",
                params={"limit": limit},
                headers=self._headers(),
            )
            resp.raise_for_status()
            data = resp.json()
            return list(data.get("updates", []))

    async def ack(self, update_ids: List[int]) -> int:
        if not update_ids:
            return 0
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                f"{self.base_url}/ack",
                json={"update_ids": update_ids},
                headers=self._headers(),
            )
            resp.raise_for_status()
            return int(resp.json().get("acked", len(update_ids)))


async def process_pending_updates(
    queue_client: WorkerQueueClient,
    bot: Bot,
    dp: Dispatcher,
    session_factory=AsyncSessionLocal,
    batch_size: int = 50,
    max_batches: int = 20,
) -> dict[str, int]:
    """
    Pull all pending Telegram updates from the Cloudflare Worker, feed each
    non-duplicate update into aiogram's Dispatcher, mark it processed in Postgres,
    and ack it on the Worker.
    """
    processed = 0
    skipped = 0
    failed = 0

    for _ in range(max_batches):
        pending = await queue_client.fetch_pending(limit=batch_size)
        if not pending:
            break

        for entry in pending:
            update_id = int(entry["update_id"])
            raw_json = entry["json"]

            async with session_factory() as check_session:
                repo = Repository(check_session)
                already_done = await repo.is_update_processed(update_id)

            if already_done:
                logger.info(f"Skipping already-processed update_id={update_id}")
                await queue_client.ack([update_id])
                skipped += 1
                continue

            try:
                update = Update.model_validate(raw_json)
                await dp.feed_update(bot, update)

                async with session_factory() as mark_session:
                    repo = Repository(mark_session)
                    await repo.mark_update_processed(update_id)
                    await mark_session.commit()

                await queue_client.ack([update_id])
                processed += 1
                logger.info(f"Processed and acked update_id={update_id}")
            except Exception as err:
                failed += 1
                logger.error(f"Failed processing update_id={update_id}: {err}", exc_info=True)

        if len(pending) < batch_size:
            break

    return {"processed": processed, "skipped": skipped, "failed": failed}


async def run_sync_once() -> dict[str, int]:
    """Entrypoint for APP_MODE=sync: drain Worker queue and run R2 purge."""
    if not settings.BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is required for APP_MODE=sync")
    if not settings.WORKER_URL or not settings.WORKER_AUTH_TOKEN:
        raise RuntimeError("WORKER_URL and WORKER_AUTH_TOKEN are required for APP_MODE=sync")

    settings.ensure_directories()
    await init_db()

    queue_client = WorkerQueueClient(
        base_url=settings.WORKER_URL,
        auth_token=settings.WORKER_AUTH_TOKEN,
    )
    bot = Bot(
        token=settings.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = create_dispatcher()

    try:
        stats = await process_pending_updates(queue_client=queue_client, bot=bot, dp=dp)
        async with AsyncSessionLocal() as purge_session:
            purged = await purge_expired_deleted_items(purge_session)
        stats["purged"] = purged
        logger.info(f"Sync run complete: {stats}")
        return stats
    finally:
        await bot.session.close()
