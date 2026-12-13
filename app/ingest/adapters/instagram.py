from __future__ import annotations

import asyncio
import re
import urllib.request
import uuid
from pathlib import Path
from typing import List, Optional
import instaloader
from loguru import logger

from app.config import settings
from app.ingest.base import IngestInput, RawItem, SourceAdapter

SHORTCODE_REGEX = re.compile(r"(?:p|reel|reels)/([A-Za-z0-9_-]+)", re.IGNORECASE)


class InstagramAdapter(SourceAdapter):
    """
    Dedicated Instagram adapter using Instaloader.
    Bypasses the login requirement for public Reels, Posts, and Carousels.
    """

    name = "instagram"

    def __init__(self) -> None:
        self._loader = instaloader.Instaloader(
            download_pictures=False,
            download_videos=False,
            download_video_thumbnails=False,
            download_geotags=False,
            download_comments=False,
            save_metadata=False,
            compress_json=False,
            quiet=True,
        )

    async def can_handle(self, input_data: IngestInput) -> bool:
        if not input_data.url:
            return False
        url_lower = input_data.url.lower()
        return "instagram.com" in url_lower or "instagr.am" in url_lower

    def _extract_shortcode(self, url: str) -> Optional[str]:
        match = SHORTCODE_REGEX.search(url)
        return match.group(1) if match else None

    async def fetch(self, input_data: IngestInput) -> List[RawItem]:
        url = input_data.url
        if not url:
            return []

        shortcode = self._extract_shortcode(url)
        if not shortcode:
            raise ValueError("Не удалось распознать ID публикации Instagram в ссылке.")

        temp_dir = settings.TEMP_DIR / str(uuid.uuid4())
        temp_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f"Fetching Instagram post via Instaloader: shortcode={shortcode}")

        def _fetch_post():
            return instaloader.Post.from_shortcode(self._loader.context, shortcode)

        try:
            post = await asyncio.to_thread(_fetch_post)
        except Exception as e:
            logger.error(f"Instaloader failed for shortcode {shortcode}: {e}")
            raise RuntimeError(f"Instagram отклонил запрос или пост закрыт: {e}") from e

        caption = post.caption or "Instagram Post"
        title = caption[:150] + "..." if len(caption) > 150 else caption
        owner = post.owner_username
        metadata = {
            "platform": "instagram",
            "shortcode": shortcode,
            "owner": owner,
            "likes": post.likes,
            "date_utc": post.date_utc.isoformat() if post.date_utc else None,
        }

        raw_items: List[RawItem] = []

        # 1. Carousel (Multiple Photos/Videos)
        if post.typename == "GraphSidecar":
            logger.info(f"Processing Instagram carousel: {shortcode}")

            def _get_nodes():
                return list(post.get_sidecar_nodes())

            nodes = await asyncio.to_thread(_get_nodes)

            for i, node in enumerate(nodes):
                node_id = f"{shortcode}_{i + 1}"
                is_video = node.is_video
                media_url = node.video_url if is_video else node.display_url
                ext = ".mp4" if is_video else ".jpg"
                mime = "video/mp4" if is_video else "image/jpeg"
                item_type = "video" if is_video else "photo"

                target_path = temp_dir / f"ig_{node_id}{ext}"
                thumb_path = None

                # Download media
                await asyncio.to_thread(urllib.request.urlretrieve, media_url, str(target_path))

                if is_video and node.display_url:
                    thumb_path = temp_dir / f"thumb_{node_id}.jpg"
                    await asyncio.to_thread(urllib.request.urlretrieve, node.display_url, str(thumb_path))

                file_size = target_path.stat().st_size if target_path.exists() else 0
                item_title = f"{title} (слайд {i + 1}/{len(nodes)})"

                raw_items.append(
                    RawItem(
                        filename=target_path.name,
                        mime_type=mime,
                        item_type=item_type,
                        media_path=target_path,
                        title=item_title,
                        description=caption,
                        source_url=url,
                        source_platform="instagram",
                        thumb_path=thumb_path,
                        file_size=file_size,
                        metadata={**metadata, "slide": i + 1, "total_slides": len(nodes)},
                    )
                )

            return raw_items

        # 2. Single Video (Reel / Video Post)
        if post.is_video:
            target_path = temp_dir / f"ig_{shortcode}.mp4"
            thumb_path = temp_dir / f"thumb_{shortcode}.jpg"

            # Download video
            await asyncio.to_thread(urllib.request.urlretrieve, post.video_url, str(target_path))
            # Download thumbnail
            if post.url:
                await asyncio.to_thread(urllib.request.urlretrieve, post.url, str(thumb_path))

            file_size = target_path.stat().st_size if target_path.exists() else 0

            return [
                RawItem(
                    filename=target_path.name,
                    mime_type="video/mp4",
                    item_type="video",
                    media_path=target_path,
                    title=title,
                    description=caption,
                    source_url=url,
                    source_platform="instagram",
                    thumb_path=thumb_path if thumb_path.exists() else None,
                    file_size=file_size,
                    metadata=metadata,
                )
            ]

        # 3. Single Image
        target_path = temp_dir / f"ig_{shortcode}.jpg"
        await asyncio.to_thread(urllib.request.urlretrieve, post.url, str(target_path))
        file_size = target_path.stat().st_size if target_path.exists() else 0

        return [
            RawItem(
                filename=target_path.name,
                mime_type="image/jpeg",
                item_type="photo",
                media_path=target_path,
                title=title,
                description=caption,
                source_url=url,
                source_platform="instagram",
                thumb_path=target_path,
                file_size=file_size,
                metadata=metadata,
            )
        ]
