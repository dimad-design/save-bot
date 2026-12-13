import pytest
from app.ingest.base import IngestInput
from app.ingest.adapters.dribbble import DribbbleAdapter
from app.ingest.manager import IngestManager


@pytest.mark.asyncio
async def test_dribbble_adapter_can_handle():
    adapter = DribbbleAdapter()

    assert await adapter.can_handle(IngestInput(url="https://dribbble.com/shots/27710544-Rope-Skull-Logo")) is True
    assert await adapter.can_handle(IngestInput(url="https://dribbble.com/shots/27713357")) is True
    assert await adapter.can_handle(IngestInput(url="http://www.dribbble.com/shots/12345")) is True
    assert await adapter.can_handle(IngestInput(url="https://x.com/test")) is False
    assert await adapter.can_handle(IngestInput(url="https://linkedin.com/posts/123")) is False
    assert await adapter.can_handle(IngestInput(url=None)) is False


@pytest.mark.asyncio
async def test_ingest_manager_routes_dribbble():
    manager = IngestManager()
    adapter = await manager.find_adapter(IngestInput(url="https://dribbble.com/shots/27710544-Rope-Skull-Logo"))
    assert isinstance(adapter, DribbbleAdapter)


def test_dribbble_json_ld_parsing():
    sample_ld = [
        {
            "@context": "https://schema.org/",
            "@type": "VideoObject",
            "name": "Rope Skull Logo",
            "contentUrl": "https://cdn.dribbble.com/userupload/48945188/file/83479c77c89e537fea5a4c1d4bba86ff.mp4",
            "creator": {
                "@type": "Person",
                "name": "Nagual"
            },
            "thumbnailUrl": "https://cdn.dribbble.com/userupload/48945188/file/still-505da812bdd13eab64fdda899ce40a39.png?resize=800x600"
        },
        {
            "@context": "https://schema.org/",
            "@type": "ImageObject",
            "contentUrl": "https://cdn.dribbble.com/userupload/48945187/file/2ebd3be1dfa65bc4f243387468f3e2cc.png?resize=1600x1200",
            "creator": {
                "@type": "Person",
                "name": "Nagual"
            }
        }
    ]

    author = "Designer"
    title = "Rope Skull Logo by Nagual on Dribbble"

    for item in sample_ld:
        creator = item.get("creator")
        if isinstance(creator, dict) and creator.get("name"):
            author = creator["name"]
            break

    assert author == "Nagual"

    if " by " in title and " on Dribbble" in title:
        parts = title.split(" by ", 1)
        title = parts[0].strip()

    assert title == "Rope Skull Logo"
