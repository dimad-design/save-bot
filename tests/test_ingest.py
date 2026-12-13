import pytest
from app.ingest.manager import extract_first_url, IngestManager
from app.ingest.base import IngestInput
from app.ingest.adapters.social import SocialMediaAdapter
from app.ingest.adapters.direct_url import DirectUrlAdapter
from app.ingest.adapters.telegram import TelegramMediaAdapter


def test_extract_first_url():
    text = "Hey check this reel: https://www.instagram.com/reel/C3abcde123/ it's amazing!"
    assert extract_first_url(text) == "https://www.instagram.com/reel/C3abcde123/"

    text2 = "No url here at all"
    assert extract_first_url(text2) is None

    text3 = "Multiple https://tiktok.com/@user/video/111 and https://youtube.com/shorts/222"
    assert extract_first_url(text3) == "https://tiktok.com/@user/video/111"


@pytest.mark.asyncio
async def test_adapters_can_handle():
    social = SocialMediaAdapter()
    direct = DirectUrlAdapter()
    tg = TelegramMediaAdapter()

    # Instagram
    assert await social.can_handle(IngestInput(url="https://www.instagram.com/reel/C123/")) is True
    # TikTok
    assert await social.can_handle(IngestInput(url="https://www.tiktok.com/@user/video/789")) is True
    # YouTube
    assert await social.can_handle(IngestInput(url="https://youtu.be/dQw4w9WgXcQ")) is True
    # X / Twitter
    assert await social.can_handle(IngestInput(url="https://x.com/user/status/123")) is True
    # Pinterest
    assert await social.can_handle(IngestInput(url="https://pin.it/456")) is True

    # Direct file
    assert await direct.can_handle(IngestInput(url="https://example.com/video.mp4")) is True
    assert await direct.can_handle(IngestInput(url="https://example.com/photo.jpg?token=abc")) is True

    # Unknown url
    assert await social.can_handle(IngestInput(url="https://wikipedia.org/wiki/Python")) is False
    assert await direct.can_handle(IngestInput(url="https://wikipedia.org/wiki/Python")) is False


@pytest.mark.asyncio
async def test_ingest_manager_with_storage_and_db(tmp_path):
    from app.storage.local import LocalStorageProvider
    from app.db.base import Base
    from app.db.repository import Repository
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

    storage = LocalStorageProvider(root_dir=tmp_path / "media")
    manager = IngestManager(storage=storage)

    # In-memory DB
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with session_maker() as session:
        repo = Repository(session)
        user = await repo.get_or_create_user(telegram_id=99999, username="bob")

        # Create a mock media file to simulate adapter output
        test_file = tmp_path / "test_download.mp4"
        test_file.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"A" * 100)

        # Create custom mock adapter
        from app.ingest.base import SourceAdapter, RawItem
        class MockAdapter(SourceAdapter):
            name = "mock"
            async def can_handle(self, input_data):
                return input_data.url == "https://mock.test/video.mp4"
            async def fetch(self, input_data):
                return [
                    RawItem(
                        filename="video.mp4",
                        mime_type="video/mp4",
                        item_type="video",
                        media_path=test_file,
                        title="Mock Video",
                        source_url=input_data.url,
                        source_platform="mock",
                        file_size=len(test_file.read_bytes()),
                    )
                ]

        manager.adapters = [MockAdapter()]
        results = await manager.ingest(
            input_data=IngestInput(url="https://mock.test/video.mp4", user_id=user.id),
            session=session,
            user_id=user.id,
        )

        assert len(results) == 1
        item, raw = results[0]
        assert item.title == "Mock Video"
        assert item.source_platform == "mock"
        assert item.storage_key.startswith(f"{user.id}/")

        # Verify file is stored in storage
        path = await storage.get_file_path(item.storage_key)
        assert path is not None
        assert path.exists()

    await engine.dispose()


def test_build_caption():
    from app.bot.handlers.links import _build_caption
    from app.db.models import Item
    from app.ingest.base import RawItem

    item = Item(
        id="test-123",
        user_id="user-1",
        title="My Cool Video",
        description="Here is the detailed description of this video.",
        item_type="video",
        storage_key="user-1/test-123/video.mp4",
        source_platform="linkedin",
        file_size=1024 * 1024 * 5, # 5 MB
        meta_info={"author": "John Doe"},
    )
    raw = RawItem(
        filename="video.mp4",
        mime_type="video/mp4",
        item_type="video",
        media_bytes=b"123",
        title="My Cool Video",
        description="Here is the detailed description of this video.",
        source_url="https://linkedin.com/posts/123",
        source_platform="linkedin",
        file_size=1024 * 1024 * 5,
        metadata={"author": "John Doe"},
    )

    caption = _build_caption(item, raw)
    assert "🎬 <b>My Cool Video</b>" in caption
    assert "Here is the detailed description" in caption
    assert "💾 <b>Сохранено:</b> LinkedIn • 👤 John Doe • 5.00 МБ" in caption
    assert len(caption) <= 1024

