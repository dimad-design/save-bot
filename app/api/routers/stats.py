from __future__ import annotations

from typing import Any, Dict
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_db_session
from app.db.models import User
from app.db.repository import Repository

router = APIRouter(prefix="/stats", tags=["Stats"])


class StatsResponse(BaseModel):
    total_items: int
    total_bytes: int
    total_size_mb: float
    total_collections: int
    platforms: Dict[str, int]


@router.get("", response_model=StatsResponse)
async def get_stats(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> StatsResponse:
    """Get library statistics for the authenticated user."""
    repo = Repository(session)
    stats = await repo.get_user_stats(user_id=current_user.id)
    total_bytes = stats["total_bytes"]

    return StatsResponse(
        total_items=stats["total_items"],
        total_bytes=total_bytes,
        total_size_mb=round(total_bytes / (1024 * 1024), 2),
        total_collections=stats["total_collections"],
        platforms=stats["platforms"],
    )
