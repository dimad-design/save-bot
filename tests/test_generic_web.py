import pytest
from app.ingest.base import IngestInput
from app.ingest.adapters.generic_web import GenericWebAdapter
from app.ingest.manager import default_ingest_manager


@pytest.mark.asyncio
async def test_generic_web_adapter_can_handle():
    adapter = GenericWebAdapter()

    assert await adapter.can_handle(IngestInput(url="https://studiodumbar.com/work/wabi"))
    assert await adapter.can_handle(IngestInput(url="https://www.behance.net/gallery/123/Cool-Project"))
    assert await adapter.can_handle(IngestInput(url="https://medium.com/@user/article-title"))
    assert not await adapter.can_handle(IngestInput(url="ftp://ftp.example.com"))
    assert not await adapter.can_handle(IngestInput(url="http://localhost:8000"))
    assert not await adapter.can_handle(IngestInput(url=""))


@pytest.mark.asyncio
async def test_ingest_manager_routes_generic_web():
    adapter = await default_ingest_manager.find_adapter(
        IngestInput(url="https://studiodumbar.com/work/wabi")
    )
    assert adapter is not None
    assert adapter.name == "generic_web"


def test_generic_web_metadata_extraction():
    adapter = GenericWebAdapter()

    sample_html = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Studio Dumbar - Wabi</title>
        <meta property="og:title" content="Wabi" />
        <meta property="og:description" content="Studio Dumbar/DEPT creates bespoke identities." />
        <meta property="og:site_name" content="Studio Dumbar" />
    </head>
    <body>
        <h1>Wabi - all-encompassing identity for the personal software creation app</h1>
        <p>Detailed case study text about the project.</p>
        <video src="https://studiodumbar.com/media/wabi.mp4"></video>
        <img src="https://studiodumbar.com/media/wabi.png" />
    </body>
    </html>
    """

    meta = adapter._extract_metadata(sample_html, "https://studiodumbar.com/work/wabi")
    assert meta["domain"] == "studiodumbar.com"
    # h1 was longer and more detailed than og:title
    assert meta["title"] == "Wabi - all-encompassing identity for the personal software creation app"
    assert "bespoke identities" in meta["description"]
    assert meta["author"] == "Studio Dumbar"

    media = adapter._extract_project_media(sample_html, "https://studiodumbar.com/work/wabi")
    video_urls = [u for t, u in media if t == "video"]
    image_urls = [u for t, u in media if t == "photo"]
    assert "https://studiodumbar.com/media/wabi.mp4" in video_urls
    assert "https://studiodumbar.com/media/wabi.png" in image_urls
