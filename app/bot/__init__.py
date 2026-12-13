from __future__ import annotations

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from loguru import logger

from app.bot.middlewares.db import DatabaseMiddleware
from app.bot.middlewares.user import UserMiddleware
from app.bot.handlers import commands, links, media, callbacks


def create_dispatcher() -> Dispatcher:
    """Create and configure the aiogram Dispatcher with middlewares and routers."""
    dp = Dispatcher(storage=MemoryStorage())

    # Register Middlewares (Order: Database first, then User)
    dp.update.outer_middleware(DatabaseMiddleware())
    dp.update.outer_middleware(UserMiddleware())

    # Include Routers (Order matters: commands first, then links and media, then callbacks)
    dp.include_router(commands.router)
    dp.include_router(links.router)
    dp.include_router(media.router)
    dp.include_router(callbacks.router)

    logger.info("Dispatcher configured with all routers and middlewares.")
    return dp


__all__ = ["create_dispatcher"]
