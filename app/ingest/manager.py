from __future__ import annotations

import re
import uuid
from typing import List, Optional, Tuple
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Item
from app.db.repository import Repository
from app.ingest.base import IngestInput, RawItem, SourceAdapter
from app.ingest.adapters.instagram import InstagramAdapter
from app.ingest.adapters.pinterest import PinterestAdapter
from app.ingest.adapters.twitter import TwitterAdapter
from app.ingest.adapters.linkedin import LinkedInAdapter
from app.ingest.adapters.dribbble import DribbbleAdapter
from app.ingest.adapters.cosmos import CosmosAdapter
from app.ingest.adapters.social import SocialMediaAdapter
from app.ingest.adapters.telegram import TelegramMediaAdapter
from app.ingest.adapters.direct_url import DirectUrlAdapter
from app.ingest.adapters.generic_web import GenericWebAdapter
from app.storage.base import StorageProvider
from app.storage import get_storage_provider
from app.ingest.media_utils import ensure_jpeg_thumbnail, probe_video_metadata

URL_REGEX = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


def extract_first_url(text: Optional[str]) -> Optional[str]:
    """Extract the first HTTP/HTTPS URL from a string."""
    if not text:
        return None
    match = URL_REGEX.search(text)
    return match.group(0) if match else None


class IngestManager:
    """Orchestrates content ingest, adapter routing, storage, and persistence."""

    def __init__(
        self,
        storage: Optional[StorageProvider] = None,
        adapters: Optional[List[SourceAdapter]] = None,
    ) -> None:
        self.storage = storage or get_storage_provider()
        self.adapters: List[SourceAdapter] = adapters or [
            InstagramAdapter(),
            PinterestAdapter(),
            TwitterAdapter(),
            LinkedInAdapter(),
            DribbbleAdapter(),
            CosmosAdapter(),
            SocialMediaAdapter(),
            DirectUrlAdapter(),
            GenericWebAdapter(),
            TelegramMediaAdapter(),
        ]

    async def find_adapter(self, input_data: IngestInput) -> Optional[SourceAdapter]:
        """Find an adapter capable of handling the input."""
        for adapter in self.adapters:
            try:
                if await adapter.can_handle(input_data):
                    return adapter
            except Exception as e:
                logger.warning(f"Error checking adapter {adapter.name}: {e}")
        return None

    async def fetch_raw(self, input_data: IngestInput) -> Tuple[Optional[str], List[RawItem]]:
        """Run the matching adapter without storing anything. Returns (adapter_name, raw items)."""
        adapter = await self.find_adapter(input_data)
        if not adapter:
            return None, []
        logger.info(f"Fetching via adapter: {adapter.name}")
        return adapter.name, (await adapter.fetch(input_data) or [])

    async def store_media(self, raw_items: List[RawItem], user_id: str, item_id: str) -> List[dict]:
        """Upload every media file of ONE resource. Returns one dict per stored file, primary first."""
        stored: List[dict] = []
        for raw_item in raw_items:
            media_source = raw_item.media_path or raw_item.media_bytes
            if not media_source:
                continue
            if raw_item.item_type == "video" and raw_item.media_path and raw_item.media_path.exists():
                try:
                    if not all(raw_item.metadata.get(k) for k in ("width", "height", "duration")):
                        meta = probe_video_metadata(raw_item.media_path)
                        for k in ("width", "height", "duration"):
                            if meta.get(k) and not raw_item.metadata.get(k):
                                raw_item.metadata[k] = meta[k]
                    raw_item.thumb_path = ensure_jpeg_thumbnail(raw_item.thumb_path, raw_item.media_path)
                except Exception as probe_err:
                    logger.debug(f"Could not probe video {raw_item.filename}: {probe_err}")

            key = await self.storage.save(user_id=user_id, item_id=item_id, filename=raw_item.filename, data=media_source)
            thumb_key: Optional[str] = None
            if raw_item.thumb_path and raw_item.thumb_path.exists() and raw_item.thumb_path != raw_item.media_path:
                thumb_key = await self.storage.save(
                    user_id=user_id, item_id=item_id, filename=f"thumb_{raw_item.thumb_path.name}", data=raw_item.thumb_path
                )
            elif raw_item.thumb_bytes:
                thumb_key = await self.storage.save(
                    user_id=user_id, item_id=item_id, filename=f"thumb_{len(stored)}.jpg", data=raw_item.thumb_bytes
                )
            stored.append(
                {
                    "key": key,
                    "thumb_key": thumb_key,
                    "kind": raw_item.item_type,
                    "mime": raw_item.mime_type,
                    "size": raw_item.file_size,
                    "width": raw_item.metadata.get("width"),
                    "height": raw_item.metadata.get("height"),
                    "duration": raw_item.metadata.get("duration"),
                }
            )
        return stored

    async def ingest(
        self,
        input_data: IngestInput,
        session: AsyncSession,
        user_id: str,
    ) -> List[Tuple[Item, RawItem]]:
        """
        Runs the ingest pipeline:
        1. Selects adapter
        2. Extracts RawItems
        3. Persists media into StorageProvider
        4. Writes metadata into Database
        5. Returns list of (Item, RawItem) tuples
        """
        adapter = await self.find_adapter(input_data)
        if not adapter:
            raise ValueError("Не найден подходящий обработчик для данного контента или ссылки.")

        logger.info(f"Ingesting via adapter: {adapter.name} (user_id={user_id})")
        raw_items = await adapter.fetch(input_data)

        if not raw_items:
            raise RuntimeError("Не удалось извлечь ни одного медиафайла.")

        repo = Repository(session)
        results: List[Tuple[Item, RawItem]] = []

        for raw_item in raw_items:
            item_id = str(uuid.uuid4())
            media_source = raw_item.media_path or raw_item.media_bytes

            if not media_source:
                logger.warning(f"RawItem {raw_item.filename} has neither media_path nor media_bytes")
                continue

            # Ensure video dimensions and Telegram-compliant thumbnail for video items
            if raw_item.item_type == "video" and raw_item.media_path and raw_item.media_path.exists():
                try:
                    if not raw_item.metadata.get("width") or not raw_item.metadata.get("height") or not raw_item.metadata.get("duration"):
                        meta = probe_video_metadata(raw_item.media_path)
                        if meta.get("width") and not raw_item.metadata.get("width"):
                            raw_item.metadata["width"] = meta["width"]
                        if meta.get("height") and not raw_item.metadata.get("height"):
                            raw_item.metadata["height"] = meta["height"]
                        if meta.get("duration") and not raw_item.metadata.get("duration"):
                            raw_item.metadata["duration"] = meta["duration"]

                    # Ensure valid JPEG thumbnail
                    raw_item.thumb_path = ensure_jpeg_thumbnail(raw_item.thumb_path, raw_item.media_path)
                except Exception as probe_err:
                    logger.debug(f"Could not probe video or thumbnail for {raw_item.filename}: {probe_err}")

            # 1. Save media to storage
            storage_key = await self.storage.save(
                user_id=user_id,
                item_id=item_id,
                filename=raw_item.filename,
                data=media_source,
            )

            # 2. Save thumbnail if present
            thumb_key: Optional[str] = None
            if raw_item.thumb_path and raw_item.thumb_path.exists():
                thumb_key = await self.storage.save(
                    user_id=user_id,
                    item_id=item_id,
                    filename=f"thumb_{raw_item.thumb_path.name}",
                    data=raw_item.thumb_path,
                )
            elif raw_item.thumb_bytes:
                thumb_key = await self.storage.save(
                    user_id=user_id,
                    item_id=item_id,
                    filename="thumb.jpg",
                    data=raw_item.thumb_bytes,
                )

            # 3. Create database record
            db_item = await repo.create_item(
                user_id=user_id,
                title=raw_item.title,
                description=raw_item.description,
                item_type=raw_item.item_type,
                storage_key=storage_key,
                thumb_key=thumb_key,
                source_url=raw_item.source_url,
                source_platform=raw_item.source_platform,
                file_size=raw_item.file_size,
                mime_type=raw_item.mime_type,
                meta_info=raw_item.metadata,
            )

            results.append((db_item, raw_item))

        return results


default_ingest_manager = IngestManager()
