from __future__ import annotations

from aiogram import Router, types, Bot, F
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import User
from app.db.repository import Repository
from app.enrich.service import enrich_item
from app.ingest.base import IngestInput
from app.ingest.manager import default_ingest_manager
from app.bot.keyboards.inline import item_actions_keyboard

router = Router(name="media")


@router.message(
    F.photo | F.video | F.document | F.audio | F.voice | F.animation
)
async def handle_direct_media_message(
    message: types.Message,
    bot: Bot,
    db_user: User,
    session: AsyncSession,
) -> None:
    """Handle direct media uploads and forwarded messages with files."""
    status_msg = await message.answer(
        "⏳ <b>Загружаю и сохраняю файл в библиотеку...</b>",
        parse_mode="HTML",
    )

    try:
        input_data = IngestInput(
            url=None,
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
            await status_msg.edit_text("❌ Не удалось сохранить файл.", parse_mode="HTML")
            return

        item, raw = results[0]
        repo = Repository(session)
        event_source = "sync" if settings.APP_MODE == "sync" else "bot"
        try:
            await enrich_item(
                session=session,
                item=item,
                user_text=message.caption,
                record_update_event=False,
                event_source=event_source,
            )
        except Exception as enrich_err:
            logger.warning(f"Enrichment failed for media item {item.id}: {enrich_err}")

        await repo.record_event(
            item_id=item.id,
            action="added",
            source=event_source,
            payload={
                "title": item.title,
                "source_platform": item.source_platform,
                "item_type": item.item_type,
                "tags": (item.tags_text.split() if item.tags_text else []),
            },
        )

        type_labels = {
            "photo": "🖼 Фотография",
            "video": "🎬 Видео",
            "document": "📄 Документ",
            "audio": "🎵 Аудио",
            "inspiration": "✨ Вдохновение",
            "repo": "🐙 Репозиторий",
            "tool": "🛠 Инструмент",
            "article": "📰 Статья",
            "read-later": "🔖 Прочитать позже",
        }
        item_label = type_labels.get(item.item_type, "📦 Файл")
        file_size_mb = item.file_size / (1024 * 1024)

        confirm_text = (
            f"✅ <b>Файл сохранён в библиотеку!</b>\n\n"
            f"📌 <b>Тип:</b> {item_label}\n"
            f"📝 <b>Название:</b> {item.title or 'Без названия'}\n"
            f"💾 <b>Размер:</b> {file_size_mb:.2f} МБ"
        )

        await status_msg.edit_text(
            confirm_text,
            reply_markup=item_actions_keyboard(item.id),
            parse_mode="HTML",
        )

        item.meta_info = {
            **(item.meta_info or {}),
            "chat_id": message.chat.id,
            "chat_message_ids": [message.message_id, status_msg.message_id],
        }
        await session.commit()

        raw.cleanup()

    except Exception as e:
        logger.error(f"Error handling direct media: {e}", exc_info=True)
        await status_msg.edit_text(
            f"❌ <b>Ошибка при сохранении файла:</b>\n<i>{str(e)[:200]}</i>",
            parse_mode="HTML",
        )
