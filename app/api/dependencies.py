from __future__ import annotations

from typing import AsyncGenerator, Optional
from fastapi import Depends, HTTPException, Header, Query, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.config import settings
from app.db.base import AsyncSessionLocal
from app.db.models import User
from app.db.repository import Repository
from app.api.auth import decode_access_token

security = HTTPBearer(auto_error=False)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provide an async database session per request."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_current_user(
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security),
    x_dev_user_id: Optional[str] = Header(None, alias="X-Dev-User-Id"),
    session: AsyncSession = Depends(get_db_session),
) -> User:
    """
    Authenticate request via Bearer JWT token.
    In DEV_MODE, falls back to X-Dev-User-Id or the primary active user for instant Swagger testing.
    """
    # 1. Bearer token
    if auth and auth.credentials:
        payload = decode_access_token(auth.credentials)
        if payload and "sub" in payload:
            user_id = payload["sub"]
            stmt = select(User).where(User.id == user_id)
            user = (await session.execute(stmt)).scalar_one_or_none()
            if user:
                return user
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный или просроченный токен авторизации",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 2. Dev mode fallback
    if settings.DEV_MODE:
        repo = Repository(session)
        if x_dev_user_id:
            stmt = select(User).where(User.id == x_dev_user_id)
            user = (await session.execute(stmt)).scalar_one_or_none()
            if user:
                return user

        # Grab first existing user or create demo user
        stmt = select(User).limit(1)
        user = (await session.execute(stmt)).scalar_one_or_none()
        if user:
            return user

        # Auto-create demo user for dev mode
        demo_user = await repo.get_or_create_user(
            telegram_id=1000001,
            username="demouser",
            first_name="Demo",
            last_name="User",
        )
        return demo_user

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Требуется авторизация (Bearer JWT)",
        headers={"WWW-Authenticate": "Bearer"},
    )
