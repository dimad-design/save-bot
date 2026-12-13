#!/usr/bin/env python3
"""
Configure Telegram Bot webhook pointing to the Cloudflare Worker trap
and optionally configure the Mini App chat menu button.

Usage:
    .venv/bin/python scripts/set_webhook.py
    .venv/bin/python scripts/set_webhook.py --delete   # revert to polling
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiogram import Bot
from aiogram.types import MenuButtonWebApp, WebAppInfo
from loguru import logger

from app.config import settings


async def run(delete: bool = False) -> None:
    if not settings.BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set in .env")

    bot = Bot(token=settings.BOT_TOKEN)
    try:
        if delete:
            await bot.delete_webhook(drop_pending_updates=False)
            logger.info("Webhook deleted.")
            return

        if not settings.WORKER_URL or not settings.WORKER_WEBHOOK_SECRET:
            raise RuntimeError("WORKER_URL and WORKER_WEBHOOK_SECRET must be set in .env")

        webhook_url = f"{settings.WORKER_URL.rstrip('/')}/tg/{settings.WORKER_WEBHOOK_SECRET}"
        await bot.set_webhook(
            url=webhook_url,
            secret_token=settings.WORKER_WEBHOOK_SECRET,
            allowed_updates=["message", "edited_message", "callback_query"],
        )
        info = await bot.get_webhook_info()
        logger.info(f"Webhook set: {info.url} (pending={info.pending_update_count})")

        if settings.WEBAPP_URL:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="Библиотека",
                    web_app=WebAppInfo(url=settings.WEBAPP_URL),
                )
            )
            logger.info(f"Mini App menu button configured: {settings.WEBAPP_URL}")
    finally:
        await bot.session.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Configure Telegram webhook & Mini App menu button.")
    parser.add_argument("--delete", action="store_true", help="Delete webhook instead of setting it")
    args = parser.parse_args()
    asyncio.run(run(delete=args.delete))


if __name__ == "__main__":
    main()
