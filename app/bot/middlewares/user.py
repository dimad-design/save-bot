from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict
from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, User as TgUser

from app.db.repository import Repository


class UserMiddleware(BaseMiddleware):
    """Automatically fetches or registers the database User on incoming events."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        tg_user: TgUser | None = data.get("event_from_user")
        repo: Repository | None = data.get("repo")

        if tg_user and repo:
            db_user = await repo.get_or_create_user(
                telegram_id=tg_user.id,
                username=tg_user.username,
                first_name=tg_user.first_name,
                last_name=tg_user.last_name,
            )
            data["db_user"] = db_user

        return await handler(event, data)
