from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, List, Optional, Sequence
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import (
    Collection,
    Event,
    Item,
    ProcessedUpdate,
    Tag,
    User,
    item_collections,
    item_tags,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_tag(name: str) -> str:
    return name.strip().lstrip("#").lower()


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

    async def record_event(
        self,
        item_id: Optional[str],
        action: str,
        source: str,
        payload: Optional[dict] = None,
        created_at: Optional[datetime] = None,
    ) -> Event:
        """Append an immutable event to the events journal."""
        event = Event(
            item_id=item_id,
            action=action,
            source=source,
            payload=payload,
            created_at=created_at or _utcnow(),
        )
        self.session.add(event)
        await self.session.flush()
        return event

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
        summary: Optional[str] = None,
        event_source: Optional[str] = None,
    ) -> Item:
        """Create a new saved item in the library and optionally record an 'added' event."""
        item = Item(
            user_id=user_id,
            title=title,
            summary=summary,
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

        if event_source:
            await self.record_event(
                item_id=item.id,
                action="added",
                source=event_source,
                payload={
                    "title": item.title,
                    "source_url": item.source_url,
                    "source_platform": item.source_platform,
                    "item_type": item.item_type,
                },
            )
        return item

    async def get_user_items(
        self,
        user_id: str,
        limit: int = 20,
        offset: int = 0,
        collection_id: Optional[str] = None,
        include_deleted: bool = False,
        include_archived: bool = True,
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
        if not include_deleted:
            stmt = stmt.where(Item.deleted_at.is_(None))
        if not include_archived:
            stmt = stmt.where(Item.archived_at.is_(None))
        if collection_id:
            stmt = stmt.join(Item.collections).where(Collection.id == collection_id)

        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_item_by_id(
        self,
        item_id: str,
        user_id: Optional[str] = None,
        include_deleted: bool = False,
    ) -> Optional[Item]:
        """Get single item by ID, optionally validating ownership."""
        stmt = (
            select(Item)
            .where(Item.id == item_id)
            .options(selectinload(Item.collections), selectinload(Item.tags))
        )
        if user_id:
            stmt = stmt.where(Item.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(Item.deleted_at.is_(None))

        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def delete_item(self, item_id: str, user_id: str) -> Optional[Item]:
        """Hard-delete an item from user library (kept for legacy API/tests)."""
        item = await self.get_item_by_id(item_id=item_id, user_id=user_id, include_deleted=True)
        if item:
            await self.session.delete(item)
            await self.session.flush()
        return item

    async def soft_delete_item(
        self,
        item_id: str,
        user_id: str,
        source: str = "bot",
    ) -> Optional[Item]:
        """Soft-delete an item by setting deleted_at and recording a 'deleted' event."""
        item = await self.get_item_by_id(item_id=item_id, user_id=user_id, include_deleted=False)
        if not item:
            return None
        item.deleted_at = _utcnow()
        await self.session.flush()
        await self.record_event(
            item_id=item.id,
            action="deleted",
            source=source,
            payload={"title": item.title, "source_url": item.source_url},
        )
        return item

    async def restore_item(
        self,
        item_id: str,
        user_id: str,
        source: str = "web",
    ) -> Optional[Item]:
        """Restore a soft-deleted item and record a 'restored' event."""
        item = await self.get_item_by_id(item_id=item_id, user_id=user_id, include_deleted=True)
        if not item or item.deleted_at is None:
            return None
        item.deleted_at = None
        await self.session.flush()
        await self.record_event(
            item_id=item.id,
            action="restored",
            source=source,
            payload={"title": item.title},
        )
        return item

    async def archive_item(
        self,
        item_id: str,
        user_id: str,
        source: str = "web",
    ) -> Optional[Item]:
        """Archive an item and record an 'archived' event."""
        item = await self.get_item_by_id(item_id=item_id, user_id=user_id, include_deleted=False)
        if not item:
            return None
        item.archived_at = _utcnow()
        await self.session.flush()
        await self.record_event(
            item_id=item.id,
            action="archived",
            source=source,
            payload={"title": item.title},
        )
        return item

    async def unarchive_item(
        self,
        item_id: str,
        user_id: str,
        source: str = "web",
    ) -> Optional[Item]:
        """Unarchive an item and record an 'unarchived' event."""
        item = await self.get_item_by_id(item_id=item_id, user_id=user_id, include_deleted=False)
        if not item:
            return None
        item.archived_at = None
        await self.session.flush()
        await self.record_event(
            item_id=item.id,
            action="unarchived",
            source=source,
            payload={"title": item.title},
        )
        return item

    async def get_or_create_tag(self, user_id: str, name: str) -> Tag:
        clean = _normalize_tag(name)
        stmt = select(Tag).where(Tag.user_id == user_id, Tag.name == clean)
        tag = (await self.session.execute(stmt)).scalar_one_or_none()
        if tag is None:
            tag = Tag(user_id=user_id, name=clean)
            self.session.add(tag)
            await self.session.flush()
        return tag

    async def set_item_tags(
        self,
        item: Item,
        user_id: str,
        tag_names: Iterable[str],
    ) -> List[str]:
        """Replace tags for an item and keep item.tags_text synchronized."""
        seen: List[str] = []
        for raw in tag_names:
            clean = _normalize_tag(raw)
            if clean and clean not in seen:
                seen.append(clean)

        await self.session.execute(delete(item_tags).where(item_tags.c.item_id == item.id))
        for name in seen:
            tag = await self.get_or_create_tag(user_id=user_id, name=name)
            await self.session.execute(
                item_tags.insert().values(item_id=item.id, tag_id=tag.id, confidence=1.0)
            )
        item.tags_text = " ".join(seen) if seen else None
        await self.session.flush()
        return seen

    async def find_item_by_chat_message_id(
        self,
        user_id: str,
        chat_id: int,
        message_id: int,
    ) -> Optional[Item]:
        """Find a non-deleted item associated with a given Telegram chat_id and message_id."""
        stmt = (
            select(Item)
            .where(Item.user_id == user_id, Item.deleted_at.is_(None))
            .order_by(Item.created_at.desc())
            .limit(250)
        )
        items = (await self.session.execute(stmt)).scalars().all()
        for item in items:
            meta = item.meta_info or {}
            if meta.get("chat_id") == chat_id and message_id in (meta.get("chat_message_ids") or []):
                return item
        return None

    async def is_update_processed(self, update_id: int) -> bool:
        stmt = select(ProcessedUpdate.update_id).where(ProcessedUpdate.update_id == update_id)
        return (await self.session.execute(stmt)).scalar_one_or_none() is not None

    async def mark_update_processed(self, update_id: int) -> None:
        if not await self.is_update_processed(update_id):
            self.session.add(ProcessedUpdate(update_id=update_id))
            await self.session.flush()

    async def get_items_due_for_purge(self, cutoff: datetime) -> Sequence[Item]:
        """Find soft-deleted items older than cutoff whose media hasn't been purged yet."""
        stmt = (
            select(Item)
            .where(Item.deleted_at.is_not(None), Item.deleted_at <= cutoff)
            .order_by(Item.deleted_at.asc())
        )
        items = (await self.session.execute(stmt)).scalars().all()
        return [it for it in items if not (it.meta_info or {}).get("media_purged")]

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
            Item.user_id == user_id,
            Item.deleted_at.is_(None),
        )
        count_res = (await self.session.execute(count_stmt)).first()
        total_items = count_res[0] if count_res else 0
        total_bytes = count_res[1] if count_res else 0

        platform_stmt = (
            select(Item.source_platform, func.count(Item.id))
            .where(Item.user_id == user_id, Item.deleted_at.is_(None))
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
