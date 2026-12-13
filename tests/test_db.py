import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from app.db.base import Base
from app.db.repository import Repository


@pytest_asyncio.fixture
async def test_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with session_maker() as session:
        yield session

    await engine.dispose()


@pytest.mark.asyncio
async def test_user_and_item_crud(test_session: AsyncSession):
    repo = Repository(test_session)

    # 1. Create or get user
    user = await repo.get_or_create_user(
        telegram_id=12345678,
        username="testuser",
        first_name="Test",
    )
    assert user.id is not None
    assert user.telegram_id == 12345678

    # 2. Update user info on subsequent fetch
    user_updated = await repo.get_or_create_user(
        telegram_id=12345678,
        username="new_username",
    )
    assert user_updated.id == user.id
    assert user_updated.username == "new_username"

    # 3. Create Item
    item = await repo.create_item(
        user_id=user.id,
        title="Cool TikTok Video",
        description="Check this out",
        item_type="video",
        storage_key=f"{user.id}/item-1/video.mp4",
        source_platform="tiktok",
        source_url="https://www.tiktok.com/@test/video/123",
        file_size=1024 * 1024 * 5,
    )
    assert item.id is not None
    assert item.source_platform == "tiktok"

    # 4. Fetch user items
    items = await repo.get_user_items(user_id=user.id)
    assert len(items) == 1
    assert items[0].id == item.id

    # 5. Create Collection and add Item
    col = await repo.get_or_create_collection(user_id=user.id, name="Inspirations")
    assert col.name == "Inspirations"

    added = await repo.add_item_to_collection(item_id=item.id, collection_id=col.id)
    assert added is True

    # 6. Check stats
    stats = await repo.get_user_stats(user_id=user.id)
    assert stats["total_items"] == 1
    assert stats["total_bytes"] == 1024 * 1024 * 5
    assert stats["total_collections"] == 1
    assert stats["platforms"].get("tiktok") == 1
