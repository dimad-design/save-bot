from __future__ import annotations

import asyncio
import sys
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand
from loguru import logger

from app.config import settings
from app.db.base import init_db
from app.bot import create_dispatcher


async def setup_bot_commands(bot: Bot) -> None:
    """Register bot command suggestions in the Telegram interface."""
    commands = [
        BotCommand(command="start", description="Запустить бота / привязать аккаунт"),
        BotCommand(command="library", description="Просмотр вашей медиатеки"),
        BotCommand(command="collections", description="Управление коллекциями"),
        BotCommand(command="stats", description="Статистика файлов и хранилища"),
        BotCommand(command="help", description="Справка и поддерживаемые сервисы"),
    ]
    await bot.set_my_commands(commands)


async def run_bot_only() -> None:
    """Run bot in standalone long-polling mode."""
    if not settings.BOT_TOKEN:
        logger.error("BOT_TOKEN is not set! Please set it in .env or environment variables.")
        sys.exit(1)

    settings.ensure_directories()
    logger.info("Initializing database...")
    await init_db()
    logger.info("Database initialized successfully.")

    bot = Bot(
        token=settings.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = create_dispatcher()
    await bot.delete_webhook(drop_pending_updates=True)
    await setup_bot_commands(bot)

    bot_info = await bot.get_me()
    logger.info(f"Bot @{bot_info.username} (ID: {bot_info.id}) is online and listening!")

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        logger.info("Shutting down bot...")
        await bot.session.close()


def main() -> None:
    """Main application entrypoint."""
    logger.remove()
    logger.add(
        sys.stderr,
        level=settings.LOG_LEVEL,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
    )

    logger.info(f"Starting Save & Content Library Platform in mode: '{settings.APP_MODE}'...")

    if settings.APP_MODE == "bot":
        asyncio.run(run_bot_only())
    else:
        import uvicorn
        logger.info(f"Starting FastAPI on http://{settings.API_HOST}:{settings.API_PORT} (Docs: http://{settings.API_HOST}:{settings.API_PORT}/docs)")
        uvicorn.run(
            "app.api.server:app",
            host=settings.API_HOST,
            port=settings.API_PORT,
            reload=False,
            log_level=settings.LOG_LEVEL.lower(),
        )


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Application stopped.")
