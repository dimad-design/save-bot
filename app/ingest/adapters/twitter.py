from __future__ import annotations

import asyncio
import json
import re
import sys
import uuid
from pathlib import Path
from typing import List, Optional, Tuple
import httpx
from loguru import logger

from app.config import settings
from app.ingest.base import IngestInput, RawItem, SourceAdapter

TWITTER_DOMAINS = ["twitter.com", "x.com", "t.co"]
TWEET_URL_REGEX = re.compile(
    r"(?:twitter\.com|x\.com)/(?:#!/)?(?P<user>[^/?#]+)/status/(?P<id>\d+)",
    re.IGNORECASE,
)


class TwitterAdapter(SourceAdapter):
    """
    Dedicated X.com / Twitter adapter.
    Extracts high-resolution multi-photo carousels, videos, tweet text, and author metadata.
    Uses a 3-tier resilient pipeline:
      Tier 1: gallery-dl (original master quality, name=orig, up to 4 images)
      Tier 2: yt-dlp (high-bitrate video/audio muxing)
      Tier 3: FxTwitter Public API (fail-safe API fallback)
    """

    name = "twitter"

    async def can_handle(self, input_data: IngestInput) -> bool:
        if not input_data.url:
            return False
        url_lower = input_data.url.lower()
        return any(domain in url_lower for domain in TWITTER_DOMAINS)

    def _extract_tweet_info(self, url: str) -> Tuple[Optional[str], Optional[str]]:
        match = TWEET_URL_REGEX.search(url)
        if match:
            return match.group("user"), match.group("id")
        return None, None

    async def fetch(self, input_data: IngestInput) -> List[RawItem]:
        url = input_data.url
        if not url:
            return []

        temp_dir = settings.TEMP_DIR / str(uuid.uuid4())
        temp_dir.mkdir(parents=True, exist_ok=True)

        user, tweet_id = self._extract_tweet_info(url)
        logger.info(f"Fetching X/Twitter post: user={user}, id={tweet_id}, url={url}")

        raw_items: List[RawItem] = []

        # -------------------------------------------------------------
        # Tier 1: Try gallery-dl (master-quality photos & videos)
        # -------------------------------------------------------------
        try:
            cmd = [
                sys.executable,
                "-m",
                "gallery_dl",
                "-D",
                str(temp_dir),
                "--write-metadata",
                "--no-mtime",
                url,
            ]
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await proc.communicate()

            media_files = sorted([
                f
                for f in temp_dir.rglob("*")
                if f.is_file()
                and f.suffix.lower() in [".jpg", ".jpeg", ".png", ".webp", ".mp4", ".mov"]
            ])

            if media_files:
                logger.info(f"gallery-dl successfully extracted {len(media_files)} files for {url}")
                metadata_dict = {}
                json_files = list(temp_dir.rglob("*.json"))
                if json_files:
                    try:
                        with open(json_files[0], "r", encoding="utf-8") as jf:
                            metadata_dict = json.load(jf)
                    except Exception as je:
                        logger.debug(f"Could not parse gallery-dl JSON: {je}")

                caption = metadata_dict.get("content") or metadata_dict.get("description") or "X Post"
                author_name = metadata_dict.get("author", {}).get("name") if isinstance(metadata_dict.get("author"), dict) else (user or "X User")
                author_handle = metadata_dict.get("author", {}).get("nick") or user or ""

                for i, media_file in enumerate(media_files):
                    ext = media_file.suffix.lower()
                    is_video = ext in [".mp4", ".mov"]
                    item_type = "video" if is_video else "photo"
                    mime_type = "video/mp4" if is_video else f"image/{ext.lstrip('.')}"
                    if ext in [".jpg", ".jpeg"]:
                        mime_type = "image/jpeg"

                    title_prefix = f"@{author_handle}: " if author_handle else ""
                    clean_caption = caption[:100] + "..." if len(caption) > 100 else caption
                    title = f"{title_prefix}{clean_caption}"
                    if len(media_files) > 1:
                        title += f" ({i + 1}/{len(media_files)})"

                    raw_items.append(
                        RawItem(
                            filename=media_file.name,
                            mime_type=mime_type,
                            item_type=item_type,
                            media_path=media_file,
                            title=title,
                            description=caption,
                            source_url=url,
                            source_platform="twitter",
                            thumb_path=media_file if not is_video else None,
                            file_size=media_file.stat().st_size,
                            metadata={
                                "platform": "twitter",
                                "tweet_id": tweet_id,
                                "author": author_name,
                                "author_handle": author_handle,
                                "media_index": i + 1,
                                "total_media": len(media_files),
                            },
                        )
                    )
                return raw_items
        except Exception as e:
            logger.warning(f"gallery-dl tier failed for X.com URL {url}: {e}")

        # -------------------------------------------------------------
        # Tier 2: Try yt-dlp (specialized for video/audio streams)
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
                logger.info(f"yt-dlp successfully extracted video for X.com URL {url}")
                vid_file = video_files[0]
                title = info.get("title") or info.get("description") or f"X Video (@{user})"
                if len(title) > 150:
                    title = title[:147] + "..."
                desc = info.get("description") or ""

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
                        source_platform="twitter",
                        thumb_path=thumb_path,
                        file_size=vid_file.stat().st_size,
                        metadata={
                            "platform": "twitter",
                            "tweet_id": tweet_id,
                            "author": info.get("uploader") or user,
                            "duration": info.get("duration"),
                        },
                    )
                ]
        except Exception as e:
            logger.warning(f"yt-dlp tier failed for X.com URL {url}: {e}")

        # -------------------------------------------------------------
        # Tier 3: FxTwitter Public API fallback (fail-safe)
        # -------------------------------------------------------------
        if tweet_id:
            try:
                logger.info(f"Trying FxTwitter API fallback for tweet {tweet_id}")
                api_url = f"https://api.fxtwitter.com/status/{tweet_id}"
                async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
                    resp = await client.get(
                        api_url,
                        headers={
                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
                        },
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        tweet = data.get("tweet") or {}
                        media_data = tweet.get("media") or {}
                        all_media = media_data.get("all") or media_data.get("photos") or []
                        if not all_media and "videos" in media_data:
                            all_media = media_data.get("videos")

                        caption = tweet.get("text") or "X Post"
                        author_info = tweet.get("author") or {}
                        author_name = author_info.get("name") or user or "X User"
                        author_handle = author_info.get("screen_name") or user or ""

                        for i, med in enumerate(all_media):
                            med_type = med.get("type", "photo")
                            raw_url = med.get("url")
                            if not raw_url:
                                continue

                            # Enhance photo URL to request master 'orig' quality
                            if med_type == "photo":
                                if "name=" in raw_url:
                                    dl_url = re.sub(r"name=\w+", "name=orig", raw_url)
                                elif "?" in raw_url:
                                    dl_url = f"{raw_url}&name=orig"
                                else:
                                    dl_url = f"{raw_url}?format=jpg&name=orig"
                                ext = ".jpg"
                                item_type = "photo"
                                mime = "image/jpeg"
                            else:
                                dl_url = raw_url
                                ext = ".mp4"
                                item_type = "video"
                                mime = "video/mp4"

                            target_file = temp_dir / f"twitter_{tweet_id}_{i + 1}{ext}"
                            dl_resp = await client.get(dl_url)
                            if dl_resp.status_code == 200:
                                target_file.write_bytes(dl_resp.content)

                                clean_caption = caption[:100] + "..." if len(caption) > 100 else caption
                                title = f"@{author_handle}: {clean_caption}" if author_handle else clean_caption
                                if len(all_media) > 1:
                                    title += f" ({i + 1}/{len(all_media)})"

                                raw_items.append(
                                    RawItem(
                                        filename=target_file.name,
                                        mime_type=mime,
                                        item_type=item_type,
                                        media_path=target_file,
                                        title=title,
                                        description=caption,
                                        source_url=url,
                                        source_platform="twitter",
                                        thumb_path=target_file if item_type == "photo" else None,
                                        file_size=target_file.stat().st_size,
                                        metadata={
                                            "platform": "twitter",
                                            "tweet_id": tweet_id,
                                            "author": author_name,
                                            "author_handle": author_handle,
                                            "likes": tweet.get("likes"),
                                            "retweets": tweet.get("retweets"),
                                            "media_index": i + 1,
                                            "total_media": len(all_media),
                                        },
                                    )
                                )

                        if raw_items:
                            logger.info(f"FxTwitter API successfully extracted {len(raw_items)} media items")
                            return raw_items
            except Exception as fe:
                logger.error(f"FxTwitter API fallback failed: {fe}")

        if not raw_items:
            raise RuntimeError("Не удалось извлечь медиа из публикации X (Twitter). Возможно, пост не содержит фото/видео или доступ ограничен.")

        return raw_items
