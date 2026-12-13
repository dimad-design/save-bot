from __future__ import annotations

import asyncio
import re
import uuid
from pathlib import Path
from typing import List, Optional
import yt_dlp
from loguru import logger

from app.config import settings
from app.ingest.base import IngestInput, RawItem, SourceAdapter
from app.ingest.media_utils import ensure_jpeg_thumbnail, probe_video_metadata

# Supported domains
SOCIAL_DOMAINS = [
    "instagram.com",
    "instagr.am",
    "tiktok.com",
    "youtube.com",
    "youtu.be",
    "twitter.com",
    "x.com",
    "pinterest.com",
    "pin.it",
    "reddit.com",
    "vimeo.com",
    "threads.net",
    "facebook.com",
    "fb.watch",
]


class SocialMediaAdapter(SourceAdapter):
    """Extracts media from social networks using yt-dlp."""

    name = "social"

    async def can_handle(self, input_data: IngestInput) -> bool:
        if not input_data.url:
            return False
        url_lower = input_data.url.lower()
        return any(domain in url_lower for domain in SOCIAL_DOMAINS)

    def _detect_platform(self, url: str) -> str:
        url_lower = url.lower()
        if "instagram.com" in url_lower or "instagr.am" in url_lower:
            return "instagram"
        if "tiktok.com" in url_lower:
            return "tiktok"
        if "youtube.com" in url_lower or "youtu.be" in url_lower:
            if "/shorts/" in url_lower:
                return "youtube_shorts"
            return "youtube"
        if "twitter.com" in url_lower or "x.com" in url_lower:
            return "twitter"
        if "pinterest.com" in url_lower or "pin.it" in url_lower:
            return "pinterest"
        if "reddit.com" in url_lower:
            return "reddit"
        if "threads.net" in url_lower:
            return "threads"
        return "web"

    async def fetch(self, input_data: IngestInput) -> List[RawItem]:
        url = input_data.url
        if not url:
            return []

        platform = self._detect_platform(url)
        temp_dir = settings.TEMP_DIR / str(uuid.uuid4())
        temp_dir.mkdir(parents=True, exist_ok=True)

        import os
        venv_bin = str(Path("./.venv/bin").resolve())
        os.environ["PATH"] = f"{venv_bin}:{os.environ.get('PATH', '')}"

        ydl_opts = {
            "outtmpl": str(temp_dir / "%(id)s.%(ext)s"),
            "format": "bestvideo*+bestaudio/best",
            "merge_output_format": "mp4",
            "noplaylist": False,
            "quiet": True,
            "no_warnings": True,
            "writethumbnail": True,
            "socket_timeout": 30,
            "nocheckcertificate": True,
            "ffmpeg_location": venv_bin,
            # Workaround for restrictions
            "http_headers": {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                )
            },
        }

        if platform in ("youtube", "youtube_shorts"):
            # Bypass YouTube "The page needs to be reloaded" bot detection and PO-token restrictions
            ydl_opts["extractor_args"] = {
                "youtube": {
                    "player_client": ["android", "ios"]
                }
            }
            ydl_opts["format"] = "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/18/best"

        def _extract() -> dict:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                return ydl.extract_info(url, download=True)

        try:
            info = await asyncio.to_thread(_extract)
        except Exception as e:
            logger.warning(f"yt-dlp extraction failed for {url}: {e}. Retrying with fallback format...")
            # Fallback to standard compatible format
            ydl_opts["format"] = "18/best" if platform in ("youtube", "youtube_shorts") else "best"
            try:
                info = await asyncio.to_thread(_extract)
            except Exception as e2:
                logger.error(f"yt-dlp extraction permanently failed for {url}: {e2}")
                raise RuntimeError(f"Не удалось извлечь медиа по ссылке: {e2}") from e2

        raw_items: List[RawItem] = []

        # Handle playlists / carousels / multi-item posts
        entries = info.get("entries") if "entries" in info and info["entries"] else [info]

        for entry in entries:
            if not entry:
                continue

            entry_id = entry.get("id", str(uuid.uuid4()))
            ext = entry.get("ext", "mp4")
            title = entry.get("title") or entry.get("description") or f"Saved {platform.title()}"
            # Truncate title if overly long
            if title and len(title) > 200:
                title = title[:197] + "..."

            description = entry.get("description")
            uploader = entry.get("uploader") or entry.get("channel") or entry.get("creator")

            # Look for downloaded file in temp_dir
            downloaded_files = list(temp_dir.glob(f"{entry_id}.*"))
            media_file: Optional[Path] = None
            thumb_file: Optional[Path] = None

            for f in downloaded_files:
                if f.suffix.lower() in [".jpg", ".jpeg", ".png", ".webp"]:
                    thumb_file = f
                elif f.suffix.lower() in [".mp4", ".mov", ".webm", ".mkv", ".mp3", ".m4a"]:
                    media_file = f

            # If no specific media_file found with entry_id, pick any video/image in temp_dir
            if not media_file:
                for f in temp_dir.glob("*"):
                    if f.suffix.lower() in [".mp4", ".mov", ".webm", ".mkv"]:
                        media_file = f
                        break
                    elif f.suffix.lower() in [".jpg", ".jpeg", ".png", ".webp"] and f != thumb_file:
                        media_file = f
                        break

            item_type = "video"
            mime_type = "video/mp4"
            if media_file:
                if media_file.suffix.lower() in [".jpg", ".jpeg", ".png", ".webp"]:
                    item_type = "photo"
                    mime_type = f"image/{media_file.suffix.lstrip('.')}"
            else:
                # If only thumbnail exists or direct photo
                if thumb_file:
                    media_file = thumb_file
                    item_type = "photo"
                    mime_type = "image/jpeg"
                else:
                    continue

            file_size = media_file.stat().st_size if media_file and media_file.exists() else 0

            # Extract width, height, duration
            width = entry.get("width")
            height = entry.get("height")
            duration = entry.get("duration")

            if item_type == "video" and media_file and media_file.exists():
                probed = probe_video_metadata(media_file)
                if probed.get("width"):
                    width = probed["width"]
                if probed.get("height"):
                    height = probed["height"]
                if probed.get("duration"):
                    duration = probed["duration"]

                # Ensure valid Telegram-compatible JPEG thumbnail
                thumb_file = ensure_jpeg_thumbnail(thumb_file, media_file)

            raw_item = RawItem(
                filename=media_file.name,
                mime_type=mime_type,
                item_type=item_type,
                media_path=media_file,
                title=title,
                description=description,
                source_url=url,
                source_platform=platform,
                thumb_path=thumb_file,
                file_size=file_size,
                metadata={
                    "platform": platform,
                    "uploader": uploader,
                    "duration": duration,
                    "width": width,
                    "height": height,
                    "view_count": entry.get("view_count"),
                    "like_count": entry.get("like_count"),
                    "original_id": entry_id,
                },
            )
            raw_items.append(raw_item)

        return raw_items
