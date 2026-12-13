from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base, normalize_async_database_url
from app.db.models import Event, Item
from app.db.repository import Repository
from app.enrich.llm import EnrichmentResult, _merge_user_overrides
from app.enrich.metadata import extract_user_hashtags, extract_user_note
from app.sync.purge import purge_expired_deleted_items
from app.sync.runner import process_pending_updates


@pytest_asyncio.fixture
async def session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    yield factory
    await engine.dispose()


def test_normalize_neon_database_url():
    url, kwargs = normalize_async_database_url(
        "postgresql://user:pass@ep-cool.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert url == "postgresql+asyncpg://user:pass@ep-cool.eu-central-1.aws.neon.tech/neondb"
    assert kwargs == {"ssl": "require"}


def test_hashtag_and_note_extraction_and_priority():
    text = "Крутая дизайн-система https://example.com/ui #inspiration #DesignSystem #Motion"
    tags = extract_user_hashtags(text)
    assert tags == ["inspiration", "designsystem", "motion"]
    assert extract_user_note(text) == "Крутая дизайн-система"

    llm_res = EnrichmentResult(
        title="Example UI",
        summary="UI kit",
        item_type="article",
        tags=["ui", "motion", "web"],
    )
    merged = _merge_user_overrides(llm_res, user_hashtags=["repo", "custom-tag"])
    assert merged.item_type == "repo"
    # shelf hashtags pick the shelf and are not kept as topic tags
    assert merged.tags[:2] == ["custom-tag", "ui"]
    assert "repo" not in merged.tags

    # legacy LLM type maps onto a shelf
    legacy = _merge_user_overrides(EnrichmentResult(item_type="article", tags=[]), user_hashtags=[])
    assert legacy.item_type == "read"
    assert _merge_user_overrides(EnrichmentResult(item_type="x", tags=[]), user_hashtags=["скилл"]).item_type == "skill"


@pytest.mark.asyncio
async def test_soft_delete_restore_archive_tags_and_events(session_factory):
    async with session_factory() as session:
        repo = Repository(session)
        user = await repo.get_or_create_user(telegram_id=123456, username="owner")
        item = await repo.create_item(
            user_id=user.id,
            title="Test Design",
            description="Great shot",
            item_type="inspiration",
            storage_key="u/i/file.jpg",
            meta_info={"chat_id": 999, "chat_message_ids": [10, 11]},
            event_source="sync",
        )
        await repo.set_item_tags(item=item, user_id=user.id, tag_names=["#Motion", "ui", "motion"])
        assert item.tags_text == "motion ui"

        found = await repo.find_item_by_chat_message_id(user_id=user.id, chat_id=999, message_id=11)
        assert found is not None and found.id == item.id

        await repo.archive_item(item.id, user.id, source="web")
        assert item.archived_at is not None

        await repo.unarchive_item(item.id, user.id, source="web")
        assert item.archived_at is None

        await repo.soft_delete_item(item.id, user.id, source="bot")
        assert item.deleted_at is not None
        assert await repo.get_item_by_id(item.id, user.id) is None
        assert await repo.get_user_items(user.id) == []

        restored = await repo.restore_item(item.id, user.id, source="web")
        assert restored is not None and restored.deleted_at is None

        events = (await session.execute(select(Event).order_by(Event.created_at.asc()))).scalars().all()
        actions = [e.action for e in events]
        assert actions == ["added", "archived", "unarchived", "deleted", "restored"]


@pytest.mark.asyncio
async def test_purge_expired_deleted_items(session_factory):
    async with session_factory() as session:
        repo = Repository(session)
        user = await repo.get_or_create_user(telegram_id=777)
        old_item = await repo.create_item(
            user_id=user.id,
            title="Old Deleted",
            description=None,
            item_type="video",
            storage_key="u/old/video.mp4",
            thumb_key="u/old/thumb.jpg",
        )
        old_item.deleted_at = datetime.now(timezone.utc) - timedelta(days=35)

        recent_item = await repo.create_item(
            user_id=user.id,
            title="Recent Deleted",
            description=None,
            item_type="photo",
            storage_key="u/new/photo.jpg",
        )
        recent_item.deleted_at = datetime.now(timezone.utc) - timedelta(days=5)
        await session.commit()

    mock_storage = AsyncMock()
    mock_storage.delete.return_value = True

    async with session_factory() as session:
        purged = await purge_expired_deleted_items(session, storage=mock_storage, retention_days=30)
        assert purged == 1

    assert mock_storage.delete.await_count == 2  # storage_key + thumb_key

    async with session_factory() as session:
        refreshed = (await session.execute(select(Item).where(Item.id == old_item.id))).scalar_one()
        assert refreshed.title == "Old Deleted"
        assert (refreshed.meta_info or {}).get("media_purged") is True
        purged_events = (
            await session.execute(select(Event).where(Event.action == "purged"))
        ).scalars().all()
        assert len(purged_events) == 1


@pytest.mark.asyncio
async def test_sync_runner_idempotency(session_factory):
    fake_queue = AsyncMock()
    fake_queue.fetch_pending.side_effect = [
        [
            {"update_id": 1001, "json": {"update_id": 1001}},
            {"update_id": 1001, "json": {"update_id": 1001}},
        ],
        [],
    ]
    fake_queue.ack.return_value = 1

    fake_dp = AsyncMock()
    fake_bot = AsyncMock()

    stats = await process_pending_updates(
        queue_client=fake_queue,
        bot=fake_bot,
        dp=fake_dp,
        session_factory=session_factory,
    )
    assert stats == {"processed": 1, "skipped": 1, "failed": 0}
    assert fake_dp.feed_update.await_count == 1
    assert fake_queue.ack.await_count == 2
