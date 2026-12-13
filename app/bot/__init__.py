from __future__ import annotations

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from loguru import logger

from app.bot.middlewares.db import DatabaseMiddleware
from app.bot.middlewares.user import UserMiddleware
from app.bot.handlers import commands, capture, callbacks


def create_dispatcher() -> Dispatcher:
    """Create and configure the aiogram Dispatcher with middlewares and routers."""
    dp = Dispatcher(storage=MemoryStorage())

    # Register Middlewares (Order: Database first, then User)
    dp.update.outer_middleware(DatabaseMiddleware())
    dp.update.outer_middleware(UserMiddleware())

    # Order matters: commands, then callbacks (incl. FSM text input), then the catch-all capture handler
    dp.include_router(commands.router)
    dp.include_router(callbacks.router)
    dp.include_router(capture.router)

    logger.info("Dispatcher configured with all routers and middlewares.")
    return dp


__all__ = ["create_dispatcher"]
