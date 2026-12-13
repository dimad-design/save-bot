from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from loguru import logger

from app.config import settings
from app.db.base import init_db
from app.api.routers import items_router, collections_router, auth_router, stats_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager for startup and shutdown events."""
    logger.info("Initializing Save & Content Library Platform API...")
    settings.ensure_directories()
    await init_db()
    logger.info("Database initialized.")

    bot_task = None
    bot_instance = None

    # Start Telegram bot in background if configured
    if settings.APP_MODE in ("all", "bot") and settings.BOT_TOKEN:
        logger.info("Launching background Telegram Bot worker...")
        from aiogram import Bot
        from aiogram.client.default import DefaultBotProperties
        from aiogram.enums import ParseMode
        from app.bot import create_dispatcher
        from app.main import setup_bot_commands

        bot = Bot(
            token=settings.BOT_TOKEN,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        bot_instance = bot
        dp = create_dispatcher()

        await bot.delete_webhook(drop_pending_updates=True)
        await setup_bot_commands(bot)
        bot_info = await bot.get_me()
        logger.info(f"Bot @{bot_info.username} (ID: {bot_info.id}) started in background polling.")

        bot_task = asyncio.create_task(
            dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
        )

    yield

    # Shutdown
    if bot_task:
        logger.info("Canceling Telegram Bot polling task...")
        bot_task.cancel()
        try:
            await bot_task
        except (asyncio.CancelledError, Exception):
            pass

    if bot_instance:
        logger.info("Closing Telegram Bot session...")
        await bot_instance.session.close()

    logger.info("Application shutdown complete.")


def create_app() -> FastAPI:
    """Build and configure the FastAPI instance."""
    app = FastAPI(
        title="Content Library Platform API",
        description=(
            "REST API для доступа к персональной медиатеке контента, "
            "сохранённого через Telegram-бота (Instagram, TikTok, YouTube Shorts, X, файлы)."
        ),
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # CORS configuration for iOS / Web clients
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Health Check
    @app.get("/health", tags=["Health"])
    async def health():
        return {"status": "ok", "app": "save-bot", "mode": settings.APP_MODE}

    # Web Gallery UI
    from app.api.web import router as web_router
    app.include_router(web_router)

    # API Routers
    app.include_router(items_router, prefix="/api/v1")
    app.include_router(collections_router, prefix="/api/v1")
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(stats_router, prefix="/api/v1")

    return app


app = create_app()
