from __future__ import annotations

from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies import get_current_user, get_db_session
from app.api.schemas.common import MessageResponse
from app.api.schemas.collections import CollectionCreateRequest, CollectionResponse
from app.db.models import Collection, User, item_collections
from app.db.repository import Repository

router = APIRouter(prefix="/collections", tags=["Collections"])


@router.get("", response_model=List[CollectionResponse])
async def list_collections(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> List[CollectionResponse]:
    """List all collections belonging to the current user with item counts."""
    # Count items per collection
    count_subquery = (
        select(item_collections.c.collection_id, func.count(item_collections.c.item_id).label("cnt"))
        .group_by(item_collections.c.collection_id)
        .subquery()
    )

    stmt = (
        select(Collection, func.coalesce(count_subquery.c.cnt, 0))
        .outerjoin(count_subquery, Collection.id == count_subquery.c.collection_id)
        .where(Collection.user_id == current_user.id)
        .order_by(Collection.created_at.asc())
    )

    rows = (await session.execute(stmt)).all()
    results = []
    for col, cnt in rows:
        results.append(
            CollectionResponse(
                id=col.id,
                user_id=col.user_id,
                name=col.name,
                description=col.description,
                items_count=cnt,
                created_at=col.created_at,
            )
        )
    return results


@router.post("", response_model=CollectionResponse, status_code=status.HTTP_201_CREATED)
async def create_collection(
    payload: CollectionCreateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> CollectionResponse:
    """Create a new collection folder."""
    repo = Repository(session)
    col = await repo.get_or_create_collection(user_id=current_user.id, name=payload.name)
    if payload.description:
        col.description = payload.description
        await session.commit()
        await session.refresh(col)

    return CollectionResponse(
        id=col.id,
        user_id=col.user_id,
        name=col.name,
        description=col.description,
        items_count=0,
        created_at=col.created_at,
    )


@router.delete("/{collection_id}", response_model=MessageResponse)
async def delete_collection(
    collection_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    """Delete a collection folder (does not delete the items inside)."""
    stmt = select(Collection).where(Collection.id == collection_id, Collection.user_id == current_user.id)
    col = (await session.execute(stmt)).scalar_one_or_none()
    if not col:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Коллекция не найдена")

    await session.delete(col)
    await session.commit()
    return MessageResponse(message="Коллекция успешно удалена")


@router.post("/{collection_id}/items/{item_id}", response_model=MessageResponse)
async def add_item_to_collection(
    collection_id: str,
    item_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    """Add an item into a collection."""
    repo = Repository(session)
    item = await repo.get_item_by_id(item_id=item_id, user_id=current_user.id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Материал не найден")

    stmt = select(Collection).where(Collection.id == collection_id, Collection.user_id == current_user.id)
    col = (await session.execute(stmt)).scalar_one_or_none()
    if not col:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Коллекция не найдена")

    added = await repo.add_item_to_collection(item_id=item_id, collection_id=collection_id)
    msg = "Материал добавлен в коллекцию" if added else "Материал уже в этой коллекции"
    return MessageResponse(message=msg)


@router.delete("/{collection_id}/items/{item_id}", response_model=MessageResponse)
async def remove_item_from_collection(
    collection_id: str,
    item_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    """Remove an item from a collection."""
    stmt = item_collections.delete().where(
        item_collections.c.item_id == item_id,
        item_collections.c.collection_id == collection_id,
    )
    await session.execute(stmt)
    await session.commit()
    return MessageResponse(message="Материал удалён из коллекции")
