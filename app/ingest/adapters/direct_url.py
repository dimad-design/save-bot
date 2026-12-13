from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import List, Optional
import aiohttp
from loguru import logger

from app.config import settings
from app.ingest.base import IngestInput, RawItem, SourceAdapter

MEDIA_EXTENSIONS = {
    ".mp4": ("video/mp4", "video"),
    ".mov": ("video/quicktime", "video"),
    ".webm": ("video/webm", "video"),
    ".jpg": ("image/jpeg", "photo"),
    ".jpeg": ("image/jpeg", "photo"),
    ".png": ("image/png", "photo"),
    ".webp": ("image/webp", "photo"),
    ".gif": ("image/gif", "photo"),
    ".mp3": ("audio/mpeg", "audio"),
    ".pdf": ("application/pdf", "document"),
}


class DirectUrlAdapter(SourceAdapter):
    """Downloads media files directly from HTTP/HTTPS URLs."""

    name = "direct_url"

    async def can_handle(self, input_data: IngestInput) -> bool:
        if not input_data.url:
            return False
        url_clean = input_data.url.split("?")[0].lower()
        return any(url_clean.endswith(ext) for ext in MEDIA_EXTENSIONS)

    async def fetch(self, input_data: IngestInput) -> List[RawItem]:
        url = input_data.url
        if not url:
            return []

        temp_dir = settings.TEMP_DIR / str(uuid.uuid4())
        temp_dir.mkdir(parents=True, exist_ok=True)

        url_path = Path(url.split("?")[0])
        ext = url_path.suffix.lower()
        mime_type, item_type = MEDIA_EXTENSIONS.get(ext, ("application/octet-stream", "document"))
        filename = url_path.name or f"file_{uuid.uuid4()}{ext}"
        target_path = temp_dir / filename

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/123.0.0.0 Safari/537.36"
            )
        }

        async with aiohttp.ClientSession(headers=headers) as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=60)) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"HTTP {resp.status} при попытке скачать файл по ссылке")

                with open(target_path, "wb") as f:
                    while True:
                        chunk = await resp.content.read(1024 * 64)
                        if not chunk:
                            break
                        f.write(chunk)

        file_size = target_path.stat().st_size
        return [
            RawItem(
                filename=filename,
                mime_type=mime_type,
                item_type=item_type,
                media_path=target_path,
                title=filename,
                description=None,
                source_url=url,
                source_platform="direct",
                file_size=file_size,
                metadata={"url": url},
            )
        ]
