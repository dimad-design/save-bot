from __future__ import annotations

from typing import AsyncGenerator, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.config import settings


class Base(DeclarativeBase):
    pass


def normalize_async_database_url(url: str) -> Tuple[str, dict]:
    """
    Normalize a PostgreSQL or SQLite URL for SQLAlchemy async engine.
    - Converts postgres:// and postgresql:// to postgresql+asyncpg://
    - Translates ?sslmode=require (Neon / libpq style) into asyncpg connect_args={"ssl": "require"}
      and strips unsupported query params (sslmode, channel_binding).
    """
    if not url:
        return url, {}

    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    connect_args: dict = {}
    if url.startswith("postgresql+asyncpg://"):
        parts = urlsplit(url)
        query_items = parse_qsl(parts.query, keep_blank_values=True)
        filtered = []
        for k, v in query_items:
            if k == "sslmode":
                if v in ("require", "verify-ca", "verify-full"):
                    connect_args["ssl"] = "require"
            elif k == "channel_binding":
                continue
            else:
                filtered.append((k, v))
        url = urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(filtered), parts.fragment)
        )

    return url, connect_args


# Ensure local sqlite directory exists if using sqlite
if "sqlite" in settings.DATABASE_URL:
    settings.ensure_directories()

_db_url, _connect_args = normalize_async_database_url(settings.DATABASE_URL)

engine: AsyncEngine = create_async_engine(
    _db_url,
    echo=False,
    future=True,
    pool_pre_ping=True,
    connect_args=_connect_args,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def init_db() -> None:
    """Create tables for local SQLite only; PostgreSQL schema is managed by Alembic."""
    if engine.dialect.name == "postgresql":
        return
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield a database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
