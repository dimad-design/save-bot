from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies import get_current_user, get_db_session
from app.api.schemas.common import MessageResponse, PaginatedResponse
from app.api.schemas.items import ItemResponse, ItemUpdateRequest
from app.db.models import Item, User, Collection
from app.db.repository import Repository
from app.storage import get_storage_provider

router = APIRouter(prefix="/items", tags=["Items"])


def _to_item_response(item: Item, request: Request) -> ItemResponse:
    """Helper to convert Item model into ItemResponse with dynamic media URLs."""
    base_url = str(request.base_url).rstrip("/")
    media_url = f"{base_url}/api/v1/items/{item.id}/media"
    thumb_url = f"{base_url}/api/v1/items/{item.id}/media?thumb=true" if item.thumb_key else None
    collection_ids = [c.id for c in item.collections]

    return ItemResponse(
        id=item.id,
        user_id=item.user_id,
        title=item.title,
        description=item.description,
        item_type=item.item_type,
        source_platform=item.source_platform,
        source_url=item.source_url,
        file_size=item.file_size,
        mime_type=item.mime_type,
        status=item.status,
        created_at=item.created_at,
        media_url=media_url,
        thumb_url=thumb_url,
        collection_ids=collection_ids,
        metadata=item.meta_info,
    )


@router.get("", response_model=PaginatedResponse[ItemResponse])
async def list_items(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    item_type: Optional[str] = Query(default=None, description="Filter by type: video, photo, document, audio"),
    collection_id: Optional[str] = Query(default=None, description="Filter by collection ID"),
    search: Optional[str] = Query(default=None, description="Keyword search in title and description"),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> PaginatedResponse[ItemResponse]:
    """List library items with pagination, filters, and keyword search."""
    stmt = (
        select(Item)
        .where(Item.user_id == current_user.id)
        .options(selectinload(Item.collections), selectinload(Item.tags))
    )

    if item_type:
        stmt = stmt.where(Item.item_type == item_type)
    if collection_id:
        stmt = stmt.join(Item.collections).where(Collection.id == collection_id)
    if search:
        search_pattern = f"%{search}%"
        stmt = stmt.where(Item.title.ilike(search_pattern) | Item.description.ilike(search_pattern))

    # Count total
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = (await session.execute(count_stmt)).scalar() or 0

    # Fetch slice
    stmt = stmt.order_by(Item.created_at.desc()).limit(limit).offset(offset)
    items = (await session.execute(stmt)).scalars().all()

    has_next = (offset + limit) < total
    item_responses = [_to_item_response(it, request) for it in items]

    return PaginatedResponse(
        items=item_responses,
        total=total,
        limit=limit,
        offset=offset,
        has_next=has_next,
    )


@router.get("/{item_id}", response_model=ItemResponse)
async def get_item(
    item_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ItemResponse:
    """Retrieve details of a single saved item."""
    repo = Repository(session)
    item = await repo.get_item_by_id(item_id=item_id, user_id=current_user.id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Материал не найден")

    return _to_item_response(item, request)


@router.get("/{item_id}/media")
async def get_item_media(
    item_id: str,
    thumb: bool = Query(default=False, description="Request thumbnail instead of full media"),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
):
    """
    Stream or download the media file.
    Supports HTTP Range requests for seamless video seek / playback in iOS and web.
    """
    repo = Repository(session)
    item = await repo.get_item_by_id(item_id=item_id, user_id=current_user.id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Материал не найден")

    storage = get_storage_provider()
    target_key = (item.thumb_key if thumb and item.thumb_key else item.storage_key)

    # Check if local storage
    local_path = await storage.get_file_path(target_key)
    if local_path and local_path.exists():
        media_type = "image/jpeg" if thumb else item.mime_type
        return FileResponse(
            path=local_path,
            media_type=media_type,
            filename=local_path.name,
        )

    # S3 Presigned URL redirect
    presigned_url = await storage.get_url(target_key)
    if presigned_url.startswith("http"):
        return RedirectResponse(url=presigned_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Файл не найден в хранилище")


@router.patch("/{item_id}", response_model=ItemResponse)
async def update_item(
    item_id: str,
    payload: ItemUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ItemResponse:
    """Update title or description of a saved item."""
    repo = Repository(session)
    item = await repo.get_item_by_id(item_id=item_id, user_id=current_user.id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Материал не найден")

    if payload.title is not None:
        item.title = payload.title
    if payload.description is not None:
        item.description = payload.description

    await session.commit()
    await session.refresh(item)
    return _to_item_response(item, request)


@router.delete("/{item_id}", response_model=MessageResponse)
async def delete_item(
    item_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    """Permanently delete an item from the library and storage."""
    repo = Repository(session)
    item = await repo.get_item_by_id(item_id=item_id, user_id=current_user.id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Материал не найден")

    # Delete from storage
    storage = get_storage_provider()
    await storage.delete(item.storage_key)
    if item.thumb_key:
        await storage.delete(item.thumb_key)

    # Delete from DB
    raw_title = (item.title or "Без названия").strip().replace("\n", " ")
    short_title = raw_title[:45] + "..." if len(raw_title) > 45 else raw_title
    short_title = short_title.strip('"').strip('“').strip('”')
    await repo.delete_item(item_id=item.id, user_id=current_user.id)
    return MessageResponse(message=f"Пост «{short_title}» успешно удалён из библиотеки")
