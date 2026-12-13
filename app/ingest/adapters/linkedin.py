from __future__ import annotations

import asyncio
import html as html_lib
import json
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
import httpx
from loguru import logger

from app.config import settings
from app.ingest.base import IngestInput, RawItem, SourceAdapter
from app.ingest.media_utils import parse_duration_seconds

LINKEDIN_DOMAINS = ["linkedin.com", "lnkd.in"]
OG_IMAGE_REGEX = re.compile(r'<meta\s+property=["\']og:image["\']\s+content=["\']([^"\']+)["\']', re.IGNORECASE)
OG_TITLE_REGEX = re.compile(r'<meta\s+property=["\']og:title["\']\s+content=["\']([^"\']+)["\']', re.IGNORECASE)
OG_DESC_REGEX = re.compile(r'<meta\s+property=["\']og:description["\']\s+content=["\']([^"\']+)["\']', re.IGNORECASE)
LICDN_IMAGE_REGEX = re.compile(r'https://media\.licdn\.com/dms/image/[^\s"\'<>]+', re.IGNORECASE)
JSON_LD_REGEX = re.compile(r'<script\s+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.DOTALL | re.IGNORECASE)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,ru;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
}


class LinkedInAdapter(SourceAdapter):
    """
    Dedicated LinkedIn adapter.
    Extracts videos, images, multi-image carousels, post text, and author metadata.
    Handles:
      - Posts: https://www.linkedin.com/posts/...
      - Feed updates: https://www.linkedin.com/feed/update/urn:li:activity:...
      - UGC posts: https://www.linkedin.com/feed/update/urn:li:ugcPost:...
      - Shortlinks: https://lnkd.in/...
    """

    name = "linkedin"

    async def can_handle(self, input_data: IngestInput) -> bool:
        if not input_data.url:
            return False
        url_lower = input_data.url.lower()
        return any(domain in url_lower for domain in LINKEDIN_DOMAINS)

    async def _resolve_canonical_url(self, url: str) -> str:
        """Follow redirects for shortlinks like lnkd.in and clean tracking parameters."""
        resolved = url
        if "lnkd.in" in url.lower():
            try:
                async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
                    resp = await client.get(url, headers=DEFAULT_HEADERS)
                    resolved = str(resp.url)
            except Exception as e:
                logger.warning(f"Could not resolve shortlink {url}: {e}")

        # Strip tracking query parameters while preserving the base post URL
        if "?" in resolved:
            base, qs = resolved.split("?", 1)
            # Remove tracking params like utm_*, rcm, etc.
            resolved = base
        return resolved

    async def fetch(self, input_data: IngestInput) -> List[RawItem]:
        raw_url = input_data.url
        if not raw_url:
            return []

        url = await self._resolve_canonical_url(raw_url)
        temp_dir = settings.TEMP_DIR / str(uuid.uuid4())
        temp_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f"Fetching LinkedIn post: {url}")

        # -------------------------------------------------------------
        # Step 1: Fetch public HTML and check JSON-LD
        # -------------------------------------------------------------
        html = ""
        try:
            async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
                resp = await client.get(url, headers=DEFAULT_HEADERS)
                if resp.status_code == 200:
                    html = resp.text
                    # Update canonical URL if redirected
                    if str(resp.url) != url and "linkedin.com" in str(resp.url):
                        url = str(resp.url).split("?")[0]
        except Exception as http_err:
            logger.warning(f"Failed to fetch LinkedIn HTML directly: {http_err}")

        # Parse JSON-LD structures from HTML
        json_ld_blocks: List[Dict[str, Any]] = []
        if html:
            for json_str in JSON_LD_REGEX.findall(html):
                try:
                    data = json.loads(json_str)
                    if isinstance(data, list):
                        json_ld_blocks.extend(d for d in data if isinstance(d, dict))
                    elif isinstance(data, dict):
                        json_ld_blocks.append(data)
                except Exception:
                    pass

        # -------------------------------------------------------------
        # Tier 1: Direct Video Extraction from JSON-LD (VideoObject)
        # -------------------------------------------------------------
        video_ld: Optional[Dict[str, Any]] = None
        for block in json_ld_blocks:
            if block.get("@type") == "VideoObject" and block.get("contentUrl"):
                video_ld = block
                break

        if video_ld and video_ld.get("contentUrl"):
            video_url = video_ld["contentUrl"]
            logger.info(f"Found direct VideoObject in LinkedIn JSON-LD: {video_url[:80]}...")
            try:
                async with httpx.AsyncClient(timeout=45.0, follow_redirects=True) as client:
                    vid_resp = await client.get(video_url, headers=DEFAULT_HEADERS)
                    if vid_resp.status_code == 200 and len(vid_resp.content) > 1024:
                        vid_file = temp_dir / f"linkedin_video_{uuid.uuid4().hex[:8]}.mp4"
                        vid_file.write_bytes(vid_resp.content)

                        # Thumbnail
                        thumb_path: Optional[Path] = None
                        thumb_url = video_ld.get("thumbnailUrl")
                        if thumb_url:
                            try:
                                thumb_resp = await client.get(thumb_url, headers=DEFAULT_HEADERS)
                                if thumb_resp.status_code == 200 and len(thumb_resp.content) > 512:
                                    thumb_file = temp_dir / f"thumb_{uuid.uuid4().hex[:8]}.jpg"
                                    thumb_file.write_bytes(thumb_resp.content)
                                    thumb_path = thumb_file
                            except Exception as thumb_err:
                                logger.warning(f"Could not download LinkedIn video thumbnail: {thumb_err}")

                        raw_headline = video_ld.get("headline") or video_ld.get("name") or "LinkedIn Video"
                        # Clean title from " | Author | comments"
                        if " | " in raw_headline:
                            title = raw_headline.split(" | ")[0].strip()
                        else:
                            title = raw_headline.strip()

                        if len(title) > 150:
                            title = title[:147] + "..."

                        desc = video_ld.get("description") or ""
                        creator = video_ld.get("creator")
                        author = creator.get("name", "LinkedIn Member") if isinstance(creator, dict) else "LinkedIn Member"

                        # Extract like count
                        likes = None
                        interactions = video_ld.get("interactionStatistic")
                        if isinstance(interactions, list):
                            for stat in interactions:
                                if isinstance(stat, dict) and "LikeAction" in str(stat.get("interactionType", "")):
                                    likes = stat.get("userInteractionCount")
                                    break

                        logger.info(f"Successfully extracted direct LinkedIn video: {title} ({vid_file.stat().st_size} bytes)")
                        return [
                            RawItem(
                                filename=vid_file.name,
                                mime_type="video/mp4",
                                item_type="video",
                                media_path=vid_file,
                                title=title,
                                description=desc,
                                source_url=url,
                                source_platform="linkedin",
                                thumb_path=thumb_path,
                                file_size=vid_file.stat().st_size,
                                metadata={
                                    "platform": "linkedin",
                                    "author": author,
                                    "likes": likes,
                                    "duration": parse_duration_seconds(video_ld.get("duration")),
                                },
                            )
                        ]
            except Exception as dl_err:
                logger.warning(f"Direct LinkedIn video download failed, falling back to yt-dlp: {dl_err}")

        # -------------------------------------------------------------
        # Tier 2: yt-dlp fallback (for LinkedIn videos not in JSON-LD)
        # -------------------------------------------------------------
        try:
            import yt_dlp

            ydl_opts = {
                "outtmpl": str(temp_dir / "%(id)s.%(ext)s"),
                "format": "bestvideo*+bestaudio/best",
                "merge_output_format": "mp4",
                "quiet": True,
                "no_warnings": True,
                "socket_timeout": 30,
                "http_headers": DEFAULT_HEADERS,
            }

            def _ytdlp_extract():
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    return ydl.extract_info(url, download=True)

            info = await asyncio.to_thread(_ytdlp_extract)
            video_files = [
                f
                for f in temp_dir.rglob("*")
                if f.is_file() and f.suffix.lower() in [".mp4", ".mov", ".mkv", ".webm"]
            ]

            if video_files:
                logger.info(f"yt-dlp successfully extracted LinkedIn video for {url}")
                vid_file = video_files[0]
                title = info.get("title") or info.get("description") or "LinkedIn Video"
                if len(title) > 150:
                    title = title[:147] + "..."

                desc = info.get("description") or ""
                author = info.get("uploader") or "LinkedIn Member"

                thumb_files = [
                    f
                    for f in temp_dir.rglob("*")
                    if f.is_file() and f.suffix.lower() in [".jpg", ".jpeg", ".png", ".webp"]
                ]
                thumb_path = thumb_files[0] if thumb_files else None

                return [
                    RawItem(
                        filename=vid_file.name,
                        mime_type="video/mp4",
                        item_type="video",
                        media_path=vid_file,
                        title=title,
                        description=desc,
                        source_url=url,
                        source_platform="linkedin",
                        thumb_path=thumb_path,
                        file_size=vid_file.stat().st_size,
                        metadata={
                            "platform": "linkedin",
                            "author": author,
                            "likes": info.get("like_count"),
                            "duration": info.get("duration"),
                        },
                    )
                ]
        except Exception as yt_err:
            logger.debug(f"yt-dlp did not extract video: {yt_err}")

        # -------------------------------------------------------------
        # Tier 3: Public HTML & JSON-LD Extractor (Images / Carousels)
        # -------------------------------------------------------------
        if not html:
            raise RuntimeError("Не удалось загрузить страницу LinkedIn. Проверьте правильность ссылки.")

        # Extract metadata from HTML
        title_match = OG_TITLE_REGEX.search(html)
        desc_match = OG_DESC_REGEX.search(html)

        raw_title = html_lib.unescape(title_match.group(1)).strip() if title_match else "LinkedIn Post"
        description = html_lib.unescape(desc_match.group(1)).strip() if desc_match else ""

        # Parse author if present in format "Author Name on LinkedIn: ..."
        author = "LinkedIn Member"
        if " on LinkedIn:" in raw_title:
            parts = raw_title.split(" on LinkedIn:", 1)
            author = parts[0].strip()
            title_text = parts[1].strip()
        else:
            title_text = raw_title

        # Check JSON-LD SocialMediaPosting for richer post data
        for ld in json_ld_blocks:
            if ld.get("@type") == "SocialMediaPosting":
                if "articleBody" in ld and ld["articleBody"]:
                    description = html_lib.unescape(ld["articleBody"]).strip()
                if "author" in ld and isinstance(ld["author"], dict):
                    author = ld["author"].get("name", author)

        clean_title = title_text or (description[:100] if description else f"Публикация {author}")
        clean_title = clean_title.strip('"').strip('“').strip('”').strip()
        if len(clean_title) > 120:
            clean_title = clean_title[:117] + "..."

        # Filter strictly for post media and exclude profile/company/avatar/banner/videocover assets
        POST_MEDIA_KEYWORDS = ["feedshare-", "article-", "sync-contract-", "dms/document/"]
        EXCLUDE_KEYWORDS = [
            "profile-",
            "displayphoto",
            "displaybackgroundimage",
            "backgroundimage",
            "framedphoto",
            "company-",
            "ghost-",
            "avatar",
            "badge",
            "logo",
            "banner",
            "cover-img",
            "mini-profile",
            "videocover",
            "thumbnail",
        ]

        def is_valid_post_media(u: str) -> bool:
            u_lower = u.lower()
            if any(ex in u_lower for ex in EXCLUDE_KEYWORDS):
                return False
            return any(kw in u_lower for kw in POST_MEDIA_KEYWORDS)

        def get_asset_id(u: str) -> str:
            m = re.search(r"/dms/image/(?:v\d+/)?([A-Za-z0-9_-]+)/", u)
            return m.group(1) if m else u.split("?")[0]

        candidates: List[str] = []

        # 1. Check og:image
        og_img_match = OG_IMAGE_REGEX.search(html)
        if og_img_match:
            img_url = og_img_match.group(1).replace("&amp;", "&")
            candidates.append(img_url)

        # 2. Check embedded images
        for img_url in LICDN_IMAGE_REGEX.findall(html):
            clean_img_url = img_url.replace("&amp;", "&").split('"')[0].split("'")[0]
            candidates.append(clean_img_url)

        # Deduplicate while preserving order and uniqueness of asset IDs
        unique_urls: List[str] = []
        seen_asset_ids = set()
        for u in candidates:
            if is_valid_post_media(u):
                aid = get_asset_id(u)
                if aid not in seen_asset_ids:
                    seen_asset_ids.add(aid)
                    unique_urls.append(u)

        if not unique_urls:
            raise RuntimeError("В данной публикации LinkedIn не найдено медиафайлов (фотографий или видео).")

        # Download discovered images
        raw_items: List[RawItem] = []
        async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
            for i, img_url in enumerate(unique_urls):
                try:
                    img_resp = await client.get(img_url, headers=DEFAULT_HEADERS)
                    if img_resp.status_code == 200 and len(img_resp.content) > 1024:
                        content_type = img_resp.headers.get("content-type", "image/jpeg")
                        ext = ".png" if "png" in content_type else ".jpg"
                        target_file = temp_dir / f"linkedin_media_{i + 1}{ext}"
                        target_file.write_bytes(img_resp.content)

                        item_title = clean_title or f"Публикация {author}"
                        if len(unique_urls) > 1:
                            item_title += f" (фото {i + 1}/{len(unique_urls)})"

                        raw_items.append(
                            RawItem(
                                filename=target_file.name,
                                mime_type=content_type if "image" in content_type else "image/jpeg",
                                item_type="photo",
                                media_path=target_file,
                                title=item_title,
                                description=description,
                                source_url=url,
                                source_platform="linkedin",
                                thumb_path=target_file,
                                file_size=target_file.stat().st_size,
                                metadata={
                                    "platform": "linkedin",
                                    "author": author,
                                    "media_index": i + 1,
                                    "total_media": len(unique_urls),
                                },
                            )
                        )
                except Exception as dl_err:
                    logger.warning(f"Could not download LinkedIn image {img_url}: {dl_err}")

        if not raw_items:
            raise RuntimeError("Не удалось выгрузить изображения из публикации LinkedIn.")

        return raw_items
