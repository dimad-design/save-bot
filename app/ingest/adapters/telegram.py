from __future__ import annotations

import uuid
from pathlib import Path
from typing import List, Optional
from loguru import logger

from app.config import settings
from app.ingest.base import IngestInput, RawItem, SourceAdapter


class TelegramMediaAdapter(SourceAdapter):
    """Handles direct media files and forwarded messages sent to the bot."""

    name = "telegram"

    async def can_handle(self, input_data: IngestInput) -> bool:
        msg = input_data.message
        if not msg:
            return False
        return bool(
            msg.photo
            or msg.video
            or msg.document
            or msg.audio
            or msg.voice
            or msg.animation
        )

    async def fetch(self, input_data: IngestInput) -> List[RawItem]:
        msg = input_data.message
        bot = input_data.bot
        if not msg or not bot:
            return []

        temp_dir = settings.TEMP_DIR / str(uuid.uuid4())
        temp_dir.mkdir(parents=True, exist_ok=True)

        caption = msg.caption or msg.text or "Saved from Telegram"
        source_platform = "telegram"

        # Check forward origin
        metadata = {}
        if hasattr(msg, "forward_origin") and msg.forward_origin:
            origin = msg.forward_origin
            metadata["forward_type"] = getattr(origin, "type", "unknown")
            if hasattr(origin, "chat"):
                metadata["forward_chat"] = getattr(origin.chat, "title", None)
            if hasattr(origin, "sender_user"):
                metadata["forward_sender"] = getattr(origin.sender_user, "full_name", None)

        # 1. Photo
        if msg.photo:
            photo = msg.photo[-1]  # Highest resolution
            file_info = await bot.get_file(photo.file_id)
            target_path = temp_dir / f"photo_{photo.file_unique_id}.jpg"
            await bot.download_file(file_info.file_path, target_path)

            file_size = target_path.stat().st_size
            return [
                RawItem(
                    filename=target_path.name,
                    mime_type="image/jpeg",
                    item_type="photo",
                    media_path=target_path,
                    title=caption[:100] if caption else "Photo",
                    description=caption,
                    source_url=None,
                    source_platform=source_platform,
                    thumb_path=target_path,
                    file_size=file_size,
                    metadata=metadata,
                )
            ]

        # 2. Video
        if msg.video:
            video = msg.video
            file_info = await bot.get_file(video.file_id)
            ext = Path(video.file_name or "video.mp4").suffix or ".mp4"
            target_path = temp_dir / f"video_{video.file_unique_id}{ext}"
            await bot.download_file(file_info.file_path, target_path)

            thumb_path = None
            if video.thumbnail:
                try:
                    thumb_info = await bot.get_file(video.thumbnail.file_id)
                    thumb_path = temp_dir / f"thumb_{video.thumbnail.file_unique_id}.jpg"
                    await bot.download_file(thumb_info.file_path, thumb_path)
                except Exception as e:
                    logger.warning(f"Could not download video thumbnail: {e}")

            file_size = target_path.stat().st_size
            metadata.update({
                "duration": video.duration,
                "width": video.width,
                "height": video.height,
            })

            return [
                RawItem(
                    filename=target_path.name,
                    mime_type=video.mime_type or "video/mp4",
                    item_type="video",
                    media_path=target_path,
                    title=video.file_name or (caption[:100] if caption else "Video"),
                    description=caption,
                    source_url=None,
                    source_platform=source_platform,
                    thumb_path=thumb_path,
                    file_size=file_size,
                    metadata=metadata,
                )
            ]

        # 3. Document
        if msg.document:
            doc = msg.document
            file_info = await bot.get_file(doc.file_id)
            clean_name = doc.file_name or f"doc_{doc.file_unique_id}.bin"
            target_path = temp_dir / clean_name
            await bot.download_file(file_info.file_path, target_path)

            file_size = target_path.stat().st_size
            mime = doc.mime_type or "application/octet-stream"
            item_type = "document"
            if mime.startswith("image/"):
                item_type = "photo"
            elif mime.startswith("video/"):
                item_type = "video"

            return [
                RawItem(
                    filename=target_path.name,
                    mime_type=mime,
                    item_type=item_type,
                    media_path=target_path,
                    title=clean_name,
                    description=caption,
                    source_url=None,
                    source_platform=source_platform,
                    file_size=file_size,
                    metadata=metadata,
                )
            ]

        # 4. Audio / Voice
        if msg.audio or msg.voice:
            audio_obj = msg.audio or msg.voice
            file_info = await bot.get_file(audio_obj.file_id)
            ext = ".mp3" if msg.audio else ".ogg"
            clean_name = getattr(audio_obj, "file_name", None) or f"audio_{audio_obj.file_unique_id}{ext}"
            target_path = temp_dir / clean_name
            await bot.download_file(file_info.file_path, target_path)

            file_size = target_path.stat().st_size
            title = getattr(audio_obj, "title", None) or getattr(audio_obj, "performer", None) or clean_name

            return [
                RawItem(
                    filename=target_path.name,
                    mime_type=getattr(audio_obj, "mime_type", "audio/mpeg"),
                    item_type="audio",
                    media_path=target_path,
                    title=title,
                    description=caption,
                    source_url=None,
                    source_platform=source_platform,
                    file_size=file_size,
                    metadata=metadata,
                )
            ]

        # 5. Animation / GIF
        if msg.animation:
            anim = msg.animation
            file_info = await bot.get_file(anim.file_id)
            target_path = temp_dir / f"gif_{anim.file_unique_id}.mp4"
            await bot.download_file(file_info.file_path, target_path)

            file_size = target_path.stat().st_size
            return [
                RawItem(
                    filename=target_path.name,
                    mime_type=anim.mime_type or "video/mp4",
                    item_type="video",
                    media_path=target_path,
                    title="GIF / Animation",
                    description=caption,
                    source_url=None,
                    source_platform=source_platform,
                    file_size=file_size,
                    metadata=metadata,
                )
            ]

        return []
