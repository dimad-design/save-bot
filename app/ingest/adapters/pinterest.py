from __future__ import annotations

import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import List, Optional
from loguru import logger

from app.config import settings
from app.ingest.base import IngestInput, RawItem, SourceAdapter

PINTEREST_DOMAINS = ["pinterest.com", "pin.it"]


class PinterestAdapter(SourceAdapter):
    """
    Dedicated Pinterest adapter using gallery-dl for maximum-resolution image extraction
    and yt-dlp fallback for video pins.
    """

    name = "pinterest"

    async def can_handle(self, input_data: IngestInput) -> bool:
        if not input_data.url:
            return False
        url_lower = input_data.url.lower()
        return any(domain in url_lower for domain in PINTEREST_DOMAINS)

    async def fetch(self, input_data: IngestInput) -> List[RawItem]:
        url = input_data.url
        if not url:
            return []

        temp_dir = settings.TEMP_DIR / str(uuid.uuid4())
        temp_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f"Fetching Pinterest pin via gallery-dl: {url}")

        # 1. Try gallery-dl first (handles image pins, carousels, and high-res originals)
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

        # Find downloaded media files
        media_files = [
            f
            for f in temp_dir.rglob("*")
            if f.is_file() and f.suffix.lower() in [".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov"]
        ]

        # 2. Fallback to yt-dlp if gallery-dl found no files
        if not media_files:
            logger.warning(
                f"gallery-dl found no media for {url} (code {proc.returncode}). Trying yt-dlp fallback..."
            )
            import yt_dlp

            ydl_opts = {
                "outtmpl": str(temp_dir / "%(id)s.%(ext)s"),
                "format": "bestvideo*+bestaudio/best",
                "merge_output_format": "mp4",
                "quiet": True,
                "no_warnings": True,
            }

            def _ytdlp_extract():
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    return ydl.extract_info(url, download=True)

            try:
                await asyncio.to_thread(_ytdlp_extract)
                media_files = [
                    f
                    for f in temp_dir.rglob("*")
                    if f.is_file() and f.suffix.lower() in [".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov"]
                ]
            except Exception as e:
                logger.error(f"yt-dlp fallback also failed for {url}: {e}")

        if not media_files:
            err_msg = stderr.decode(errors="ignore").strip() if stderr else "Файлы не найдены"
            raise RuntimeError(f"Не удалось выгрузить контент с Pinterest: {err_msg}")

        # Try to find metadata JSON file
        metadata_dict = {}
        json_files = list(temp_dir.rglob("*.json"))
        if json_files:
            try:
                with open(json_files[0], "r", encoding="utf-8") as jf:
                    metadata_dict = json.load(jf)
            except Exception as je:
                logger.debug(f"Could not parse metadata JSON: {je}")

        title = (
            metadata_dict.get("title")
            or metadata_dict.get("description")
            or "Pinterest Pin"
        )
        if len(title) > 150:
            title = title[:147] + "..."

        description = metadata_dict.get("description") or metadata_dict.get("title") or ""
        author = metadata_dict.get("user", {}).get("username") if isinstance(metadata_dict.get("user"), dict) else metadata_dict.get("author")

        raw_items: List[RawItem] = []
        for i, media_file in enumerate(media_files):
            ext = media_file.suffix.lower()
            is_video = ext in [".mp4", ".mov", ".webm"]
            item_type = "video" if is_video else "photo"
            mime_type = "video/mp4" if is_video else f"image/{ext.lstrip('.')}"
            if ext in [".jpg", ".jpeg"]:
                mime_type = "image/jpeg"

            item_title = title if len(media_files) == 1 else f"{title} ({i + 1}/{len(media_files)})"
            file_size = media_file.stat().st_size

            raw_items.append(
                RawItem(
                    filename=media_file.name,
                    mime_type=mime_type,
                    item_type=item_type,
                    media_path=media_file,
                    title=item_title,
                    description=description,
                    source_url=url,
                    source_platform="pinterest",
                    thumb_path=media_file if not is_video else None,
                    file_size=file_size,
                    metadata={
                        "platform": "pinterest",
                        "author": author,
                        "board": metadata_dict.get("board", {}).get("name") if isinstance(metadata_dict.get("board"), dict) else None,
                        "pin_id": metadata_dict.get("id"),
                    },
                )
            )

        return raw_items
