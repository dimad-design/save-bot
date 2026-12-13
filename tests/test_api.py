import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app.api.server import app
from app.api.dependencies import get_db_session
from app.db.base import Base
from app.db.repository import Repository
from app.storage.local import LocalStorageProvider
from app.storage import get_storage_provider


@pytest_asyncio.fixture
async def test_api_session(tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with session_maker() as session:
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def client(test_api_session: AsyncSession):
    async def override_get_db():
        yield test_api_session

    app.dependency_overrides[get_db_session] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_health_check(client: AsyncClient):
    resp = await client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["app"] == "save-bot"


@pytest.mark.asyncio
async def test_auth_link_token(client: AsyncClient):
    resp = await client.post("/api/v1/auth/link-token")
    assert resp.status_code == 200
    data = resp.json()
    assert "token" in data
    assert "bot_url" in data
    assert "start=" in data["bot_url"]


@pytest.mark.asyncio
async def test_collections_api(client: AsyncClient):
    # 1. Create collection
    create_resp = await client.post(
        "/api/v1/collections",
        json={"name": "UI Design", "description": "Inspiring design clips"},
    )
    assert create_resp.status_code == 201
    col_data = create_resp.json()
    assert col_data["name"] == "UI Design"
    col_id = col_data["id"]

    # 2. List collections
    list_resp = await client.get("/api/v1/collections")
    assert list_resp.status_code == 200
    collections = list_resp.json()
    assert len(collections) >= 1
    assert any(c["id"] == col_id for c in collections)

    # 3. Delete collection
    del_resp = await client.delete(f"/api/v1/collections/{col_id}")
    assert del_resp.status_code == 200


@pytest.mark.asyncio
async def test_items_and_media_streaming(client: AsyncClient, test_api_session: AsyncSession, tmp_path):
    repo = Repository(test_api_session)
    user = await repo.get_or_create_user(telegram_id=88888, username="alice")

    storage = LocalStorageProvider(root_dir=tmp_path / "media")
    # Patch storage provider to use tmp_path
    import app.storage
    app.storage._provider = storage

    test_bytes = b"fake video content for streaming test"
    storage_key = await storage.save(
        user_id=user.id,
        item_id="item-streaming-1",
        filename="video.mp4",
        data=test_bytes,
    )

    item = await repo.create_item(
        user_id=user.id,
        title="Streaming Test Video",
        description="Testing media streaming endpoint",
        item_type="video",
        storage_key=storage_key,
        source_platform="instagram",
        file_size=len(test_bytes),
        mime_type="video/mp4",
    )

    # 1. List items
    list_resp = await client.get("/api/v1/items")
    assert list_resp.status_code == 200
    data = list_resp.json()
    assert data["total"] >= 1
    assert any(it["id"] == item.id for it in data["items"])

    # 2. Get single item
    item_resp = await client.get(f"/api/v1/items/{item.id}")
    assert item_resp.status_code == 200
    assert item_resp.json()["title"] == "Streaming Test Video"

    # 3. Stream media
    media_resp = await client.get(f"/api/v1/items/{item.id}/media")
    assert media_resp.status_code == 200
    assert media_resp.content == test_bytes

    # 4. Stats
    stats_resp = await client.get("/api/v1/stats")
    assert stats_resp.status_code == 200
    assert stats_resp.json()["total_items"] >= 1
