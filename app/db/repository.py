from __future__ import annotations

from typing import List, Optional, Sequence
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import User, Item, Collection, Tag, item_collections, item_tags


class Repository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_or_create_user(
        self,
        telegram_id: int,
        username: Optional[str] = None,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
    ) -> User:
        """Fetch user by Telegram ID or create a new user."""
        stmt = select(User).where(User.telegram_id == telegram_id)
        result = await self.session.execute(stmt)
        user = result.scalar_one_or_none()

        if user is None:
            user = User(
                telegram_id=telegram_id,
                username=username,
                first_name=first_name,
                last_name=last_name,
            )
            self.session.add(user)
            await self.session.flush()
        else:
            # Update profile info if changed
            changed = False
            if username and user.username != username:
                user.username = username
                changed = True
            if first_name and user.first_name != first_name:
                user.first_name = first_name
                changed = True
            if last_name and user.last_name != last_name:
                user.last_name = last_name
                changed = True
            if changed:
                await self.session.flush()

        return user

    async def link_user_account(self, telegram_id: int, linked_account_id: str) -> Optional[User]:
        """Link Telegram user to iOS / web application user ID."""
        user = await self.get_or_create_user(telegram_id=telegram_id)
        user.linked_account_id = linked_account_id
        await self.session.flush()
        return user

    async def create_item(
        self,
        user_id: str,
        title: Optional[str],
        description: Optional[str],
        item_type: str,
        storage_key: str,
        thumb_key: Optional[str] = None,
        source_url: Optional[str] = None,
        source_platform: str = "direct",
        file_size: int = 0,
        mime_type: str = "application/octet-stream",
        meta_info: Optional[dict] = None,
    ) -> Item:
        """Create a new saved item in the library."""
        item = Item(
            user_id=user_id,
            title=title,
            description=description,
            item_type=item_type,
            storage_key=storage_key,
            thumb_key=thumb_key,
            source_url=source_url,
            source_platform=source_platform,
            file_size=file_size,
            mime_type=mime_type,
            meta_info=meta_info,
            status="stored",
        )
        self.session.add(item)
        await self.session.flush()
        return item

    async def get_user_items(
        self,
        user_id: str,
        limit: int = 20,
        offset: int = 0,
        collection_id: Optional[str] = None,
    ) -> Sequence[Item]:
        """List user items with optional collection filter and pagination."""
        stmt = (
            select(Item)
            .where(Item.user_id == user_id)
            .order_by(Item.created_at.desc())
            .limit(limit)
            .offset(offset)
            .options(selectinload(Item.collections), selectinload(Item.tags))
        )
        if collection_id:
            stmt = stmt.join(Item.collections).where(Collection.id == collection_id)

        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_item_by_id(self, item_id: str, user_id: Optional[str] = None) -> Optional[Item]:
        """Get single item by ID, optionally validating ownership."""
        stmt = (
            select(Item)
            .where(Item.id == item_id)
            .options(selectinload(Item.collections), selectinload(Item.tags))
        )
        if user_id:
            stmt = stmt.where(Item.user_id == user_id)

        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def delete_item(self, item_id: str, user_id: str) -> Optional[Item]:
        """Delete an item from user library."""
        item = await self.get_item_by_id(item_id=item_id, user_id=user_id)
        if item:
            await self.session.delete(item)
            await self.session.flush()
        return item

    async def get_or_create_collection(self, user_id: str, name: str) -> Collection:
        """Get existing collection by name or create a new one."""
        stmt = select(Collection).where(Collection.user_id == user_id, Collection.name == name)
        result = await self.session.execute(stmt)
        collection = result.scalar_one_or_none()

        if collection is None:
            collection = Collection(user_id=user_id, name=name)
            self.session.add(collection)
            await self.session.flush()

        return collection

    async def get_user_collections(self, user_id: str) -> Sequence[Collection]:
        """List all collections belonging to a user."""
        stmt = select(Collection).where(Collection.user_id == user_id).order_by(Collection.created_at.asc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def add_item_to_collection(self, item_id: str, collection_id: str) -> bool:
        """Add item to a collection."""
        stmt = select(item_collections).where(
            item_collections.c.item_id == item_id,
            item_collections.c.collection_id == collection_id,
        )
        existing = (await self.session.execute(stmt)).first()
        if existing:
            return False

        insert_stmt = item_collections.insert().values(
            item_id=item_id,
            collection_id=collection_id,
        )
        await self.session.execute(insert_stmt)
        await self.session.flush()
        return True

    async def get_user_stats(self, user_id: str) -> dict:
        """Get library statistics for user: count, size, platform breakdown."""
        count_stmt = select(func.count(Item.id), func.coalesce(func.sum(Item.file_size), 0)).where(
            Item.user_id == user_id
        )
        count_res = (await self.session.execute(count_stmt)).first()
        total_items = count_res[0] if count_res else 0
        total_bytes = count_res[1] if count_res else 0

        platform_stmt = (
            select(Item.source_platform, func.count(Item.id))
            .where(Item.user_id == user_id)
            .group_by(Item.source_platform)
        )
        platforms = dict((await self.session.execute(platform_stmt)).all())

        col_stmt = select(func.count(Collection.id)).where(Collection.user_id == user_id)
        total_collections = (await self.session.execute(col_stmt)).scalar() or 0

        return {
            "total_items": total_items,
            "total_bytes": total_bytes,
            "total_collections": total_collections,
            "platforms": platforms,
        }
