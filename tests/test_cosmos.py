import pytest
from app.ingest.base import IngestInput
from app.ingest.adapters.cosmos import CosmosAdapter
from app.ingest.manager import IngestManager


@pytest.mark.asyncio
async def test_cosmos_adapter_can_handle():
    adapter = CosmosAdapter()

    assert await adapter.can_handle(IngestInput(url="https://www.cosmos.so/e/1928240344")) is True
    assert await adapter.can_handle(IngestInput(url="https://cosmos.so/e/1928240344")) is True
    assert await adapter.can_handle(IngestInput(url="https://cdn.cosmos.so/ae8474bb-fe0b-4c90-9a65-5343bf5df51a")) is True
    assert await adapter.can_handle(IngestInput(url="https://www.cosmos.so/n8steele")) is True
    assert await adapter.can_handle(IngestInput(url="https://dribbble.com/shots/123")) is False
    assert await adapter.can_handle(IngestInput(url="https://x.com/test")) is False
    assert await adapter.can_handle(IngestInput(url=None)) is False


@pytest.mark.asyncio
async def test_ingest_manager_routes_cosmos():
    manager = IngestManager()
    adapter = await manager.find_adapter(IngestInput(url="https://www.cosmos.so/e/1928240344"))
    assert isinstance(adapter, CosmosAdapter)


def test_cosmos_extract_element_data():
    adapter = CosmosAdapter()

    sample_html = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Open</title>
        <meta property="og:title" content="Found on Cosmos"/>
        <meta property="og:description" content="A Pinterest pin added by n8steele on Jun 30, 2025. The author is Henrie Ekemezie."/>
        <meta property="og:image" content="https://cdn.cosmos.so/ae8474bb-fe0b-4c90-9a65-5343bf5df51a"/>
        <script type="application/ld+json">
        {
            "@context": "https://schema.org",
            "@type": "ImageObject",
            "name": "Element #1928240344",
            "url": "https://www.cosmos.so/e/1928240344",
            "description": "A Pinterest pin added by n8steele on Jun 30, 2025. The author is Henrie Ekemezie.",
            "contentUrl": "https://cdn.cosmos.so/ae8474bb-fe0b-4c90-9a65-5343bf5df51a",
            "thumbnailUrl": "https://cdn.cosmos.so/ae8474bb-fe0b-4c90-9a65-5343bf5df51a",
            "width": 1080,
            "height": 1080,
            "sameAs": "https://www.instagram.com/p/DJzTz4YN9Ez/",
            "author": {"@type": "Person", "name": "n8steele", "url": "https://www.cosmos.so/n8steele"},
            "creator": {"@type": "Person", "name": "Henrie Ekemezie"}
        }
        </script>
    </head>
    <body></body>
    </html>
    """

    data = adapter._extract_element_data(sample_html, "https://www.cosmos.so/e/1928240344")

    assert data["element_id"] == "1928240344"
    assert data["content_url"] == "https://cdn.cosmos.so/ae8474bb-fe0b-4c90-9a65-5343bf5df51a"
    assert data["media_type"] == "photo"
    assert data["title"] == "Element #1928240344"
    assert data["author"] == "Henrie Ekemezie"
    assert data["creator"] == "Henrie Ekemezie"
    assert data["curator"] == "n8steele"
    assert data["width"] == 1080
    assert data["height"] == 1080
    assert "A Pinterest pin added by n8steele" in data["description"]


def test_cosmos_clean_text():
    adapter = CosmosAdapter()
    raw = "An AI-generated, fictional campaign for <n>Adidas Originals</n> featuring the character <n>Jake</n>."
    cleaned = adapter._clean_text(raw)
    assert cleaned == "An AI-generated, fictional campaign for Adidas Originals featuring the character Jake."
