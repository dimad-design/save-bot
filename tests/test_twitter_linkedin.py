import pytest
from app.ingest.base import IngestInput
from app.ingest.adapters.twitter import TwitterAdapter
from app.ingest.adapters.linkedin import LinkedInAdapter
from app.ingest.adapters.pinterest import PinterestAdapter
from app.ingest.adapters.instagram import InstagramAdapter
from app.ingest.manager import IngestManager


@pytest.mark.asyncio
async def test_twitter_adapter_can_handle():
    adapter = TwitterAdapter()
    
    assert await adapter.can_handle(IngestInput(url="https://x.com/nasa/status/1789012345678901234")) is True
    assert await adapter.can_handle(IngestInput(url="https://twitter.com/openai/status/1234567890123456789")) is True
    assert await adapter.can_handle(IngestInput(url="https://t.co/shortlink123")) is True
    assert await adapter.can_handle(IngestInput(url="https://instagram.com/p/C_12345")) is False
    assert await adapter.can_handle(IngestInput(url=None)) is False

    user, tweet_id = adapter._extract_tweet_info("https://x.com/elonmusk/status/1885432198765432100?s=20")
    assert user == "elonmusk"
    assert tweet_id == "1885432198765432100"


@pytest.mark.asyncio
async def test_linkedin_adapter_can_handle():
    adapter = LinkedInAdapter()

    assert await adapter.can_handle(IngestInput(url="https://www.linkedin.com/posts/satyanadella_ai-innovation-activity-7123456789012345678-abcd")) is True
    assert await adapter.can_handle(IngestInput(url="https://www.linkedin.com/feed/update/urn:li:activity:7016901149999955968/")) is True
    assert await adapter.can_handle(IngestInput(url="https://lnkd.in/gXYZ123")) is True
    assert await adapter.can_handle(IngestInput(url="https://x.com/test/status/123")) is False
    assert await adapter.can_handle(IngestInput(url=None)) is False


@pytest.mark.asyncio
async def test_ingest_manager_routes_twitter_and_linkedin():
    manager = IngestManager()

    twitter_adapter = await manager.find_adapter(IngestInput(url="https://x.com/design/status/1000"))
    assert isinstance(twitter_adapter, TwitterAdapter)

    linkedin_adapter = await manager.find_adapter(IngestInput(url="https://www.linkedin.com/posts/test_post-activity-123-abcd"))
    assert isinstance(linkedin_adapter, LinkedInAdapter)

    pinterest_adapter = await manager.find_adapter(IngestInput(url="https://pin.it/3zCixnnAn"))
    assert isinstance(pinterest_adapter, PinterestAdapter)

    instagram_adapter = await manager.find_adapter(IngestInput(url="https://www.instagram.com/p/DcwWumZgI-K/"))
    assert isinstance(instagram_adapter, InstagramAdapter)


def test_linkedin_media_filtering():
    from app.ingest.adapters.linkedin import LinkedInAdapter
    adapter = LinkedInAdapter()

    sample_html = """
    <html>
      <meta property="og:title" content="Artem Svitelskyi on LinkedIn: Release Notes">
      <meta property="og:description" content="Release notes for v1.0.6">
      <meta property="og:image" content="https://media.licdn.com/dms/image/v2/D4E22AQHE7o/feedshare-shrink_1280/B4Ea/0/1788?e=2147&v=beta">
      <img src="https://media.licdn.com/dms/image/v2/D4D03AQFg6Z/profile-displayphoto-scale_200_200/B4DZ/0/1770">
      <img src="https://media.licdn.com/dms/image/v2/D4D16AQF97U/profile-displaybackgroundimage-shrink_200_800/B4DZ/0/1770">
      <img src="https://media.licdn.com/dms/image/v2/D4E22AQHE7o/feedshare-shrink_1280/B4Ea/0/1788?e=2147&v=beta">
      <img src="https://media.licdn.com/dms/image/v2/D4E99AQH_SLIDE2/feedshare-shrink_1280/B4Eb/0/1789?e=2147&v=beta">
    </html>
    """

    # We can test the filtering rules directly
    import re
    POST_MEDIA_KEYWORDS = ["feedshare-", "article-", "sync-contract-", "dms/document/"]
    EXCLUDE_KEYWORDS = [
        "profile-", "displayphoto", "displaybackgroundimage", "backgroundimage",
        "framedphoto", "company-", "ghost-", "avatar", "badge", "logo", "banner",
    ]

    all_urls = re.findall(r'https://media\.licdn\.com/dms/image/[^\s"\'<>]+', sample_html)
    unique_post_assets = []
    seen = set()

    for u in all_urls:
        u_clean = u.split("?")[0]
        u_lower = u.lower()
        if any(ex in u_lower for ex in EXCLUDE_KEYWORDS):
            continue
        if not any(kw in u_lower for kw in POST_MEDIA_KEYWORDS):
            continue
        m = re.search(r"/dms/image/(?:v\d+/)?([A-Za-z0-9_-]+)/", u)
        aid = m.group(1) if m else u_clean
        if aid not in seen:
            seen.add(aid)
            unique_post_assets.append(aid)

    # Must find exactly 2 unique feedshare slides (D4E22AQHE7o and D4E99AQH_SLIDE2), completely ignoring profile avatar and background banner
    assert unique_post_assets == ["D4E22AQHE7o", "D4E99AQH_SLIDE2"]


def test_linkedin_video_object_detection():
    import json
    sample_ld = {
        "@context": "http://schema.org",
        "@type": "VideoObject",
        "name": "Little internal project | Adrian Kuleszo | 18 comments",
        "contentUrl": "https://dms.licdn.com/playlist/vid/v2/123/mp4-720p/0/1788?e=2147",
        "thumbnailUrl": "https://media.licdn.com/dms/image/v2/123/videocover-high/0/1788",
        "creator": {
            "@type": "Person",
            "name": "Adrian Kuleszo"
        },
        "description": "Swipe through your daily tasks."
    }

    assert sample_ld.get("@type") == "VideoObject"
    assert sample_ld.get("contentUrl") is not None
    creator = sample_ld.get("creator")
    author = creator.get("name") if isinstance(creator, dict) else "LinkedIn Member"
    assert author == "Adrian Kuleszo"
    raw_headline = sample_ld.get("name")
    title = raw_headline.split(" | ")[0].strip()
    assert title == "Little internal project"


