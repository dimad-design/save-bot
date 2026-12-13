"""Single entry point for everything the user sends: links, posts, forwarded collections, media, prompts."""
from __future__ import annotations

from typing import List

from aiogram import Bot, F, Router, types
from aiogram.types import FSInputFile
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.reply import capture_keyboard, capture_summary, item_card, item_keyboard
from app.capture.processor import SavedResource, process_capture
from app.config import settings
from app.db.models import User
from app.ingest.media_utils import parse_duration_seconds

router = Router(name="capture")


def _input_media(raw, caption=None):
    path = raw.media_path
    if not path or not path.exists():
        return None
    if raw.file_size and raw.file_size / (1024 * 1024) > settings.MAX_FILE_SIZE_MB:
        return None
    file = FSInputFile(path, filename=raw.filename)
    if raw.item_type == "photo":
        return types.InputMediaPhoto(media=file, caption=caption, parse_mode="HTML")
    if raw.item_type == "video":
        kwargs = {"media": file, "caption": caption, "parse_mode": "HTML", "supports_streaming": True}
        if raw.thumb_path and raw.thumb_path.exists() and raw.thumb_path != path:
            kwargs["thumbnail"] = FSInputFile(raw.thumb_path)
        w, h = raw.metadata.get("width"), raw.metadata.get("height")
        if w and h:
            kwargs["width"], kwargs["height"] = int(w), int(h)
        dur = parse_duration_seconds(raw.metadata.get("duration"))
        if dur:
            kwargs["duration"] = dur
        return types.InputMediaVideo(**kwargs)
    return None


async def _send_media_card(message: types.Message, saved: SavedResource) -> List[int]:
    """Send the saved media back with its card. Returns sent message ids (empty if nothing was sent)."""
    item = saved.item
    caption = item_card(item, limit=1024)
    medias = [m for m in (_input_media(r) for r in saved.raws[:10]) if m is not None]
    if not medias:
        return []
    try:
        if len(medias) == 1:
            m = medias[0]
            kwargs = {"caption": caption, "parse_mode": "HTML", "reply_markup": item_keyboard(item.id)}
            if isinstance(m, types.InputMediaPhoto):
                sent = await message.answer_photo(photo=m.media, **kwargs)
            else:
                extra = {k: getattr(m, k) for k in ("thumbnail", "width", "height", "duration") if getattr(m, k, None)}
                sent = await message.answer_video(video=m.media, supports_streaming=True, **extra, **kwargs)
            return [sent.message_id]
        sent_group = await message.answer_media_group(media=medias)
        card = await message.answer(caption, parse_mode="HTML", reply_markup=item_keyboard(item.id))
        return [m.message_id for m in sent_group] + [card.message_id]
    except Exception as err:
        logger.warning(f"Could not send media back to chat: {err}")
        return []


@router.message(F.photo | F.video | F.document | F.animation | F.audio | F.voice | (F.text & ~F.text.startswith("/")))
async def handle_capture(message: types.Message, bot: Bot, db_user: User, session: AsyncSession) -> None:
    event_source = "sync" if settings.APP_MODE == "sync" else "bot"
    status_msg = None
    if not message.media_group_id:
        status_msg = await message.answer("⏳ <b>Разбираю…</b>", parse_mode="HTML")

    outcome = None
    try:
        outcome = await process_capture(message, bot, session, db_user, event_source=event_source)

        if outcome.appended_to_album:
            await session.commit()
            try:
                await message.delete()
            except Exception:
                pass
            return

        if status_msg is None:
            status_msg = await message.answer("⏳ <b>Разбираю…</b>", parse_mode="HTML")

        if not outcome.saved:
            await status_msg.edit_text("🤷 Не нашёл здесь, что сохранить.", parse_mode="HTML")
            await session.commit()
            return

        related_ids: List[int] = []
        if len(outcome.saved) == 1:
            saved = outcome.saved[0]
            sent_ids: List[int] = []
            if settings.SEND_MEDIA_TO_CHAT and saved.is_new and saved.raws and saved.item.item_type == "media":
                sent_ids = await _send_media_card(message, saved)
            if sent_ids:
                await status_msg.delete()
                related_ids = sent_ids
            else:
                text = item_card(saved.item) if saved.is_new else capture_summary([], [saved.item], [saved.item] if saved.restored else None)
                await status_msg.edit_text(text, parse_mode="HTML", reply_markup=item_keyboard(saved.item.id),
                                           disable_web_page_preview=True)
                related_ids = [status_msg.message_id]
        else:
            await status_msg.edit_text(
                capture_summary(outcome.new_items, outcome.duplicates, outcome.restored),
                parse_mode="HTML",
                reply_markup=capture_keyboard(outcome.capture.id),
                disable_web_page_preview=True,
            )
            related_ids = [status_msg.message_id]

        for it in outcome.new_items:
            meta = dict(it.meta_info or {})
            meta["chat_id"] = message.chat.id
            meta["chat_message_ids"] = related_ids
            it.meta_info = meta
        await session.commit()

        try:
            await message.delete()
        except Exception as err:
            logger.debug(f"Could not delete user message {message.message_id}: {err}")
    except Exception as err:
        logger.error(f"Capture failed: {err}", exc_info=True)
        await session.rollback()
        text = f"❌ <b>Не получилось разобрать:</b>\n<i>{str(err)[:200]}</i>"
        if status_msg:
            await status_msg.edit_text(text, parse_mode="HTML")
        else:
            await message.answer(text, parse_mode="HTML")
    finally:
        if outcome:
            for s in outcome.saved:
                for r in s.raws:
                    r.cleanup()
