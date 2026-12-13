from __future__ import annotations

import html as html_lib
from pathlib import Path
from typing import List, Optional
from aiogram import Router, types, Bot, F
from aiogram.types import FSInputFile
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import Item, User
from app.db.repository import Repository
from app.enrich.service import enrich_item
from app.ingest.base import IngestInput, RawItem
from app.ingest.manager import default_ingest_manager, extract_first_url
from app.ingest.media_utils import parse_duration_seconds
from app.bot.keyboards.inline import item_actions_keyboard

router = Router(name="links")


def _build_caption(
    item: Item,
    raw: Optional[RawItem] = None,
    total_count: int = 1,
    total_size_mb: Optional[float] = None,
) -> str:
    """Builds a unified caption combining title, description, and download report."""
    title = (item.title or "Медиа").strip()
    desc = (item.description or (raw.description if raw else "") or "").strip()
    icon = "🎬" if item.item_type == "video" else ("🎵" if item.item_type == "audio" else "🖼")

    platform_names = {
        "instagram": "Instagram",
        "tiktok": "TikTok",
        "youtube": "YouTube",
        "youtube_shorts": "YouTube Shorts",
        "twitter": "X / Twitter",
        "pinterest": "Pinterest",
        "linkedin": "LinkedIn",
        "dribbble": "Dribbble",
        "cosmos": "Cosmos",
        "direct": "Прямая ссылка",
    }
    if item.source_platform in platform_names:
        plat = platform_names[item.source_platform]
    elif item.source_platform and "." in item.source_platform:
        plat = item.source_platform.lower()
    else:
        plat = (item.source_platform or "").title() or "Веб"

    size_mb = (raw.file_size / (1024 * 1024)) if (raw and raw.file_size) else ((item.file_size or 0) / (1024 * 1024))

    author = None
    if raw and raw.metadata and raw.metadata.get("author"):
        author = raw.metadata["author"]
    elif item.meta_info and item.meta_info.get("author"):
        author = item.meta_info["author"]

    author_clean = author.strip() if isinstance(author, str) else ""
    generic_authors = {"designer", "linkedin member", "instagram user", "twitter user", "member", "none"}
    if author_clean and author_clean.lower() not in generic_authors and author_clean.lower() != plat.lower():
        author_part = f" • 👤 {html_lib.escape(author_clean)}"
    else:
        author_part = ""

    if total_size_mb is not None and total_count > 1:
        report_footer = f"\n\n💾 <b>Сохранено:</b> {plat}{author_part} ({total_count} шт. • {total_size_mb:.2f} МБ)"
    else:
        report_footer = f"\n\n💾 <b>Сохранено:</b> {plat}{author_part} • {size_mb:.2f} МБ"

    safe_title = html_lib.escape(title)
    safe_desc = html_lib.escape(desc)

    if safe_desc and safe_desc != safe_title:
        clean_title = safe_title.rstrip(".… ")
        if safe_desc.startswith(clean_title):
            main_body = f"{icon} {safe_desc}"
        else:
            main_body = f"{icon} <b>{safe_title}</b>\n\n{safe_desc}"
    else:
        main_body = f"{icon} <b>{safe_title}</b>"

    # Telegram caption limit is 1024 characters
    max_body_len = 1024 - len(report_footer) - 5
    if len(main_body) > max_body_len:
        main_body = main_body[:max_body_len - 3] + "..."

    return f"{main_body}{report_footer}"


@router.message(F.text.regexp(r"https?://[^\s<>\"']+"))
async def handle_link_message(
    message: types.Message,
    bot: Bot,
    db_user: User,
    session: AsyncSession,
) -> None:
    """Detect and process URLs from social media and websites."""
    url = extract_first_url(message.text)
    if not url:
        return

    status_msg = await message.answer(
        "⏳ <b>Анализирую ссылку и готовлю медиа...</b>",
        parse_mode="HTML",
    )

    try:
        input_data = IngestInput(
            url=url,
            message=message,
            bot=bot,
            user_id=db_user.id,
        )

        results = await default_ingest_manager.ingest(
            input_data=input_data,
            session=session,
            user_id=db_user.id,
        )

        if not results:
            await status_msg.edit_text(
                "❌ Не удалось извлечь медиафайл по указанной ссылке.",
                parse_mode="HTML",
            )
            return

        # Enrich each saved item (hashtags, OG/GitHub, DeepSeek, optional Workers AI embedding)
        # and record an 'added' event in the audit journal.
        repo = Repository(session)
        event_source = "sync" if settings.APP_MODE == "sync" else "bot"
        for it, _ in results:
            try:
                await enrich_item(
                    session=session,
                    item=it,
                    user_text=message.text,
                    record_update_event=False,
                    event_source=event_source,
                )
            except Exception as enrich_err:
                logger.warning(f"Enrichment failed for item {it.id}: {enrich_err}")
            await repo.record_event(
                item_id=it.id,
                action="added",
                source=event_source,
                payload={
                    "title": it.title,
                    "source_url": it.source_url,
                    "source_platform": it.source_platform,
                    "item_type": it.item_type,
                    "tags": (it.tags_text.split() if it.tags_text else []),
                },
            )

        sent_media_ids: List[int] = []

        # Send media back to chat if enabled (like @saveasbot)
        if settings.SEND_MEDIA_TO_CHAT:
            if len(results) > 1:
                # Multiple items / Carousel
                media_group = []
                total_size_mb = sum((r.file_size or 0) for _, r in results if r) / (1024 * 1024)
                for idx, (item, raw) in enumerate(results[:10]):
                    if not raw.media_path or not raw.media_path.exists():
                        continue
                    media_size_mb = raw.file_size / (1024 * 1024)
                    if media_size_mb > settings.MAX_FILE_SIZE_MB:
                        continue
                    input_file = FSInputFile(raw.media_path, filename=raw.filename)
                    caption = _build_caption(item, raw, total_count=len(results), total_size_mb=total_size_mb) if idx == 0 else None
                    media_kind = raw.item_type if raw else item.item_type
                    if media_kind == "photo":
                        media_group.append(types.InputMediaPhoto(media=input_file, caption=caption, parse_mode="HTML"))
                    elif media_kind == "video":
                        thumb_file = FSInputFile(raw.thumb_path) if raw.thumb_path and raw.thumb_path.exists() else None
                        w = (raw.metadata or {}).get("width") or (item.meta_info or {}).get("width")
                        h = (raw.metadata or {}).get("height") or (item.meta_info or {}).get("height")
                        d = (raw.metadata or {}).get("duration") or (item.meta_info or {}).get("duration")
                        vm_kwargs = {
                            "media": input_file,
                            "caption": caption,
                            "parse_mode": "HTML",
                            "thumbnail": thumb_file,
                            "supports_streaming": True,
                        }
                        if w and h:
                            vm_kwargs["width"] = int(w)
                            vm_kwargs["height"] = int(h)
                        dur = parse_duration_seconds(d)
                        if dur:
                            vm_kwargs["duration"] = dur
                        media_group.append(types.InputMediaVideo(**vm_kwargs))
                if media_group:
                    try:
                        sent_msgs = await message.answer_media_group(media=media_group)
                        sent_media_ids.extend([m.message_id for m in sent_msgs])
                    except Exception as mg_err:
                        logger.warning(f"Could not send media group: {mg_err}")
            elif len(results) == 1:
                item, raw = results[0]
                if raw.media_path and raw.media_path.exists():
                    media_size_mb = raw.file_size / (1024 * 1024)
                    if media_size_mb <= settings.MAX_FILE_SIZE_MB:
                        input_file = FSInputFile(raw.media_path, filename=raw.filename)
                        caption = _build_caption(item, raw)

                        try:
                            sent_msg = None
                            media_kind = raw.item_type if raw else item.item_type
                            if media_kind == "video":
                                thumb_file = FSInputFile(raw.thumb_path) if raw.thumb_path and raw.thumb_path.exists() else None
                                w = (raw.metadata or {}).get("width") or (item.meta_info or {}).get("width")
                                h = (raw.metadata or {}).get("height") or (item.meta_info or {}).get("height")
                                d = (raw.metadata or {}).get("duration") or (item.meta_info or {}).get("duration")
                                video_kwargs = {
                                    "video": input_file,
                                    "thumbnail": thumb_file,
                                    "caption": caption,
                                    "parse_mode": "HTML",
                                    "reply_markup": item_actions_keyboard(item.id),
                                    "supports_streaming": True,
                                }
                                if w and h:
                                    video_kwargs["width"] = int(w)
                                    video_kwargs["height"] = int(h)
                                dur = parse_duration_seconds(d)
                                if dur:
                                    video_kwargs["duration"] = dur
                                sent_msg = await message.answer_video(**video_kwargs)
                            elif media_kind == "photo":
                                sent_msg = await message.answer_photo(
                                    photo=input_file,
                                    caption=caption,
                                    parse_mode="HTML",
                                    reply_markup=item_actions_keyboard(item.id),
                                )
                            elif media_kind == "audio":
                                sent_msg = await message.answer_audio(
                                    audio=input_file,
                                    caption=caption,
                                    parse_mode="HTML",
                                    reply_markup=item_actions_keyboard(item.id),
                                )
                            else:
                                sent_msg = await message.answer_document(
                                    document=input_file,
                                    caption=caption,
                                    parse_mode="HTML",
                                    reply_markup=item_actions_keyboard(item.id),
                                )
                            if sent_msg:
                                sent_media_ids.append(sent_msg.message_id)
                        except Exception as send_err:
                            logger.warning(f"Could not send media file directly to chat: {send_err}")

        primary_item, primary_raw = results[0]
        status_msg_alive = True

        # If single media was sent with unified caption and buttons, delete temporary status_msg!
        # This combines everything into EXACTLY ONE message in the chat.
        if sent_media_ids and len(results) == 1:
            try:
                await status_msg.delete()
                status_msg_alive = False
            except Exception as del_err:
                logger.debug(f"Could not delete status message: {del_err}")

        # If status_msg is still alive (albums without button support on media group, or failed media sending):
        if status_msg_alive:
            platform_names = {
                "instagram": "Instagram",
                "tiktok": "TikTok",
                "youtube": "YouTube",
                "youtube_shorts": "YouTube Shorts",
                "twitter": "X / Twitter",
                "pinterest": "Pinterest",
                "linkedin": "LinkedIn",
                "dribbble": "Dribbble",
                "cosmos": "Cosmos",
                "direct": "Прямая ссылка",
            }
            if primary_item.source_platform in platform_names:
                plat = platform_names[primary_item.source_platform]
            elif primary_item.source_platform and "." in primary_item.source_platform:
                plat = primary_item.source_platform.lower()
            else:
                plat = (primary_item.source_platform or "").title() or "Веб"
            count_str = f" ({len(results)} шт.)" if len(results) > 1 else ""

            if sent_media_ids and len(results) > 1:
                # Minimal action bar for albums (Telegram doesn't allow inline buttons on albums)
                total_mb = sum((it.file_size or 0) for it, _ in results) / (1024 * 1024)
                confirm_text = (
                    f"💾 <b>Альбом сохранён в библиотеку:</b> {plat}{count_str} • {total_mb:.2f} МБ"
                )
            else:
                desc_line = ""
                if primary_item.description:
                    clean_desc = primary_item.description.strip()
                    if len(clean_desc) > 150:
                        clean_desc = clean_desc[:147] + "..."
                    desc_line = f"\n📄 <b>Описание:</b> {html_lib.escape(clean_desc)}\n"

                confirm_text = (
                    f"✅ <b>Сохранено в библиотеку!</b>\n\n"
                    f"📌 <b>Источник:</b> {plat}{count_str}\n"
                    f"📝 <b>Название:</b> {html_lib.escape(primary_item.title or 'Без названия')}"
                    f"{desc_line}"
                    f"💾 <b>Размер:</b> {(primary_item.file_size or 0) / (1024 * 1024):.2f} МБ"
                )

            await status_msg.edit_text(
                confirm_text,
                reply_markup=item_actions_keyboard(primary_item.id),
                parse_mode="HTML",
            )

        # Track all chat message IDs associated with this post (user link, bot status card if kept, sent media)
        all_related_msg_ids = [message.message_id] + sent_media_ids
        if status_msg_alive:
            all_related_msg_ids.append(status_msg.message_id)

        for it, _ in results:
            current_meta = dict(it.meta_info or {})
            current_meta["chat_id"] = message.chat.id
            current_meta["chat_message_ids"] = list(set(all_related_msg_ids))
            it.meta_info = current_meta

        await session.commit()

        # Delete user's original link message upon successful processing to keep chat clean
        try:
            await message.delete()
        except Exception as del_user_msg_err:
            logger.debug(f"Could not delete user link message {message.message_id}: {del_user_msg_err}")

        # Cleanup temporary files
        for _, raw in results:
            raw.cleanup()

    except Exception as e:
        logger.error(f"Error handling link {url}: {e}", exc_info=True)
        await status_msg.edit_text(
            f"❌ <b>Ошибка при обработке ссылки:</b>\n"
            f"<i>{str(e)[:200]}</i>\n\n"
            f"Убедитесь, что публикация общедоступна (не из закрытого профиля).",
            parse_mode="HTML",
        )
