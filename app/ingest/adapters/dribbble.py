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
from playwright.async_api import async_playwright

from app.config import settings
from app.ingest.base import IngestInput, RawItem, SourceAdapter

DRIBBBLE_DOMAINS = ["dribbble.com"]

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,ru;q=0.8",
}


class DribbbleAdapter(SourceAdapter):
    """
    Dedicated Dribbble adapter.
    Extracts high-resolution images, master retina illustrations, MP4 showcase videos,
    and post metadata (creator, title, description) from Dribbble shots.
    Bypasses AWS WAF Bot Control challenge via headless Chromium.
    """

    name = "dribbble"

    async def can_handle(self, input_data: IngestInput) -> bool:
        if not input_data.url:
            return False
        url_lower = input_data.url.lower()
        return any(domain in url_lower for domain in DRIBBBLE_DOMAINS)

    async def _extract_page_data_via_browser(self, url: str) -> Dict[str, Any]:
        """Runs headless Chromium to solve AWS WAF challenge and extract page metadata/media."""
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                context = await browser.new_context(
                    user_agent=DEFAULT_HEADERS["User-Agent"],
                    viewport={"width": 1280, "height": 800},
                )
                page = await context.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                # Allow AWS WAF challenge script to complete execution and set token
                await page.wait_for_timeout(3000)

                data = await page.evaluate(
                    """() => {
                    const getMeta = (name) => {
                        const el = document.querySelector(`meta[property="${name}"]`) 
                            || document.querySelector(`meta[name="${name}"]`);
                        return el ? el.getAttribute('content') : null;
                    };

                    const rawTitle = getMeta('og:title') || document.title || 'Dribbble Shot';
                    const rawDesc = getMeta('og:description') || getMeta('description') || '';
                    const ogImage = getMeta('og:image');
                    const ogVideo = getMeta('og:video');

                    // Parse application/ld+json objects
                    const ldObjects = [];
                    document.querySelectorAll('script[type="application/ld+json"]').forEach(s => {
                        try {
                            const parsed = JSON.parse(s.innerText);
                            if (Array.isArray(parsed)) {
                                ldObjects.push(...parsed);
                            } else if (parsed && typeof parsed === 'object') {
                                ldObjects.push(parsed);
                            }
                        } catch(e) {}
                    });

                    // Collect video elements
                    const domVideos = [];
                    document.querySelectorAll('video').forEach(v => {
                        const src = v.currentSrc || v.src;
                        if (src) domVideos.push(src);
                        v.querySelectorAll('source').forEach(s => {
                            if (s.src) domVideos.push(s.src);
                        });
                    });

                    // Collect main shot images
                    const domImages = [];
                    document.querySelectorAll('.shot-media-container img, .media-container img, article img, main img').forEach(img => {
                        const src = img.src || img.getAttribute('data-src');
                        if (src && src.includes('cdn.dribbble.com/userupload') && !src.includes('avatar')) {
                            domImages.push(src);
                        }
                    });

                    return {
                        rawTitle,
                        rawDesc,
                        ogImage,
                        ogVideo,
                        ldObjects,
                        domVideos,
                        domImages
                    };
                }"""
                )
                return data
            finally:
                await browser.close()

    async def fetch(self, input_data: IngestInput) -> List[RawItem]:
        url = input_data.url
        if not url:
            return []

        temp_dir = settings.TEMP_DIR / str(uuid.uuid4())
        temp_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f"Fetching Dribbble shot via browser: {url}")
        page_data = await self._extract_page_data_via_browser(url)

        raw_title = page_data.get("rawTitle", "Dribbble Shot")
        raw_desc = page_data.get("rawDesc", "")
        ld_objects = page_data.get("ldObjects", [])

        # 1. Parse Author & Title
        author = "Designer"
        title = raw_title

        for item in ld_objects:
            creator = item.get("creator")
            if isinstance(creator, dict) and creator.get("name"):
                author = creator["name"]
                break
            elif isinstance(creator, str):
                author = creator
                break

        # Clean title (remove "by Author on Dribbble" or "on Dribbble")
        if " by " in title and " on Dribbble" in title:
            parts = title.split(" by ", 1)
            title = parts[0].strip()
            after_by = parts[1]
            if " on Dribbble" in after_by and author == "Designer":
                author = after_by.split(" on Dribbble")[0].strip()
        elif " on Dribbble" in title:
            title = title.replace(" on Dribbble", "").strip()

        title = title.strip('"').strip('“').strip('”').strip()
        if not title or title.lower() in ["dribbble", "uh-oh!"]:
            title = f"Дизайн от {author}"

        clean_desc = html_lib.unescape(raw_desc).strip()

        # 2. Collect candidate media
        media_items: List[Dict[str, Optional[str]]] = []

        for item in ld_objects:
            obj_type = item.get("@type")
            content_url = item.get("contentUrl")
            if not content_url:
                continue

            # Strip resize/crop params to request the uncompressed master original file
            clean_url = re.sub(r"\?.*$", "", content_url)

            if obj_type == "VideoObject":
                thumb_url = item.get("thumbnailUrl")
                if thumb_url:
                    thumb_url = re.sub(r"\?.*$", "", thumb_url)
                media_items.append({
                    "type": "video",
                    "url": clean_url,
                    "thumb_url": thumb_url,
                })
            elif obj_type == "ImageObject":
                media_items.append({
                    "type": "photo",
                    "url": clean_url,
                    "thumb_url": clean_url,
                })

        # Fallbacks if JSON-LD was empty
        if not media_items:
            for vid in page_data.get("domVideos", []):
                clean_vid = re.sub(r"\?.*$", "", vid)
                media_items.append({"type": "video", "url": clean_vid, "thumb_url": None})

        if not media_items and page_data.get("ogVideo"):
            clean_og_vid = re.sub(r"\?.*$", "", page_data["ogVideo"])
            media_items.append({"type": "video", "url": clean_og_vid, "thumb_url": None})

        if not media_items:
            for img in page_data.get("domImages", []):
                clean_img = re.sub(r"\?.*$", "", img)
                media_items.append({"type": "photo", "url": clean_img, "thumb_url": clean_img})

        if not media_items and page_data.get("ogImage"):
            clean_og_img = re.sub(r"\?.*$", "", page_data["ogImage"])
            media_items.append({"type": "photo", "url": clean_og_img, "thumb_url": clean_og_img})

        # Deduplicate preserving order
        unique_media: List[Dict[str, Optional[str]]] = []
        seen_urls = set()
        for m in media_items:
            m_url = m.get("url")
            if m_url and m_url not in seen_urls:
                seen_urls.add(m_url)
                unique_media.append(m)

        if not unique_media:
            raise RuntimeError("Не удалось найти медиафайлы в публикации Dribbble.")

        logger.info(f"Dribbble extracted {len(unique_media)} media candidate(s) for '{title}' by '{author}'")

        # 3. Download master media from Dribbble CDN
        raw_items: List[RawItem] = []
        async with httpx.AsyncClient(timeout=35.0, follow_redirects=True) as client:
            for i, item_spec in enumerate(unique_media):
                media_url = item_spec["url"]
                item_media_type = item_spec.get("type", "photo")
                thumb_url = item_spec.get("thumb_url")

                try:
                    resp = await client.get(media_url, headers=DEFAULT_HEADERS)
                    if resp.status_code != 200 or len(resp.content) < 512:
                        logger.warning(f"Failed to download Dribbble asset {media_url}: HTTP {resp.status_code}")
                        continue

                    content_type = resp.headers.get("content-type", "").lower()
                    if "video" in content_type or media_url.endswith(".mp4"):
                        ext = ".mp4"
                        item_type = "video"
                        mime_type = "video/mp4"
                    elif "gif" in content_type or media_url.endswith(".gif"):
                        ext = ".gif"
                        item_type = "animation"
                        mime_type = "image/gif"
                    elif "png" in content_type or media_url.endswith(".png"):
                        ext = ".png"
                        item_type = "photo"
                        mime_type = "image/png"
                    else:
                        ext = ".jpg"
                        item_type = "photo"
                        mime_type = "image/jpeg"

                    target_file = temp_dir / f"dribbble_{i + 1}{ext}"
                    target_file.write_bytes(resp.content)

                    # Thumbnail handling
                    thumb_path: Optional[Path] = None
                    if item_type == "video" and thumb_url:
                        try:
                            thumb_resp = await client.get(thumb_url, headers=DEFAULT_HEADERS)
                            if thumb_resp.status_code == 200 and len(thumb_resp.content) > 512:
                                thumb_ext = ".png" if "png" in thumb_resp.headers.get("content-type", "") else ".jpg"
                                thumb_file = temp_dir / f"dribbble_{i + 1}_thumb{thumb_ext}"
                                thumb_file.write_bytes(thumb_resp.content)
                                thumb_path = thumb_file
                        except Exception as thumb_err:
                            logger.warning(f"Could not download thumbnail for {media_url}: {thumb_err}")
                    elif item_type in ["photo", "animation"]:
                        thumb_path = target_file

                    item_title = title
                    if len(unique_media) > 1:
                        item_title += f" (арт {i + 1}/{len(unique_media)})"

                    raw_items.append(
                        RawItem(
                            filename=target_file.name,
                            mime_type=mime_type,
                            item_type=item_type,
                            media_path=target_file,
                            title=item_title,
                            description=clean_desc,
                            source_url=url,
                            source_platform="dribbble",
                            thumb_path=thumb_path,
                            file_size=target_file.stat().st_size,
                            metadata={
                                "platform": "dribbble",
                                "author": author,
                                "media_index": i + 1,
                                "total_media": len(unique_media),
                            },
                        )
                    )
                except Exception as dl_err:
                    logger.warning(f"Error downloading Dribbble media {media_url}: {dl_err}")

        if not raw_items:
            raise RuntimeError("Не удалось сохранить медиафайлы из публикации Dribbble.")

        return raw_items
