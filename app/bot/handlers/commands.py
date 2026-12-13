from __future__ import annotations

from aiogram import Router, types
from aiogram.filters import Command, CommandStart, CommandObject
from loguru import logger

from app.config import settings
from app.db.models import User
from app.db.repository import Repository
from app.bot.keyboards.inline import library_keyboard, webapp_open_keyboard

router = Router(name="commands")


@router.message(CommandStart())
async def cmd_start(
    message: types.Message,
    command: CommandObject,
    db_user: User,
    repo: Repository,
) -> None:
    """Handle /start command, with support for deep-linking account tokens."""
    token = command.args
    if token:
        # Deep-link linking token from iOS app
        await repo.link_user_account(telegram_id=message.from_user.id, linked_account_id=token)
        await message.answer(
            "🔗 <b>Аккаунт успешно привязан!</b>\n\n"
            "Теперь все материалы, которые вы отправляете этому боту, будут мгновенно доступны "
            "в вашем iOS-приложении в единой медиатеке.",
            parse_mode="HTML",
        )
        return

    text = (
        f"👋 Привет, <b>{message.from_user.first_name}</b>!\n\n"
        "Я твой персональный бот для <b>быстрого сохранения контента и ведения медиатеки</b>.\n\n"
        "📥 <b>Как мной пользоваться:</b>\n"
        "• Отправь мне ссылку на <b>Instagram</b> (Reels, посты, карусели)\n"
        "• Ссылку на <b>TikTok</b> (видео без водяных знаков)\n"
        "• Ссылку на <b>YouTube Shorts</b>, <b>X / Twitter</b>, <b>Pinterest</b>\n"
        "• Ссылку на <b>Cosmos</b>, <b>Dribbble</b>, <b>LinkedIn</b> или веб-дизайн кейсы\n"
        "• Или просто перешли фото/видео/документ из любого чата\n\n"
        "⚡ Я моментально скачаю медиа и сохраню его в твоё персональное облачное хранилище.\n\n"
        "📂 <b>Управление библиотекой:</b>\n"
        "/library — Список сохранённых материалов\n"
        "/collections — Папки и коллекции\n"
        "/stats — Статистика библиотеки\n"
        "/del — Удалить материал (ответом на сообщение)\n"
        "/help — Подробная справка"
    )
    kb = webapp_open_keyboard(settings.WEBAPP_URL) if settings.WEBAPP_URL else None
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@router.message(Command("help"))
async def cmd_help(message: types.Message) -> None:
    """Handle /help command."""
    text = (
        "💡 <b>Справка по боту Save & Library</b>\n\n"
        "<b>Поддерживаемые площадки:</b>\n"
        "• <b>Cosmos:</b> Элементы визуальной курации (cosmos.so), мудборды и пины.\n"
        "• <b>Dribbble:</b> Высококачественные шоты, иллюстрации и видео.\n"
        "• <b>LinkedIn:</b> Посты и видеоролики.\n"
        "• <b>Instagram:</b> Reels, видео, одиночные фото, многостраничные карусели.\n"
        "• <b>TikTok:</b> Видеоролики в оригинальном качестве без логотипов/водяных знаков.\n"
        "• <b>YouTube:</b> Shorts и видеоролики.\n"
        "• <b>X (Twitter):</b> Видеоклипы и изображения из твитов.\n"
        "• <b>Pinterest:</b> Пины с картинками и видео.\n"
        "• <b>Веб-сайты и портфолио:</b> Кейсы студий (Studio Dumbar и др.).\n"
        "• <b>Файлы Telegram:</b> Фотографии без сжатия, видео, аудиозаписи, голосовые, документы.\n\n"
        "<b>Управление контентом:</b>\n"
        "Под каждым сохраненным материалом есть кнопка <code>[📁 В коллекцию]</code>, "
        "позволяющая рассортировать контент по тематическим папкам.\n\n"
        "<b>Команды:</b>\n"
        "/library — Просмотр библиотеки\n"
        "/collections — Ваши коллекции\n"
        "/stats — Статистика файлов\n\n"
        "<i>Если ссылка закрытая или из приватного профиля, убедитесь, что пост общедоступен.</i>"
    )
    await message.answer(text, parse_mode="HTML")


@router.message(Command("library"))
async def cmd_library(
    message: types.Message,
    db_user: User,
    repo: Repository,
) -> None:
    """Handle /library command to view saved items."""
    page = 1
    page_size = 6
    items = await repo.get_user_items(user_id=db_user.id, limit=page_size + 1, offset=0)
    has_next = len(items) > page_size
    current_items = items[:page_size]

    if not current_items:
        await message.answer(
            "📭 <b>Ваша библиотека пока пуста.</b>\n\n"
            "Отправьте мне ссылку из соцсетей или любой медиафайл, чтобы начать собирать коллекцию!",
            parse_mode="HTML",
        )
        return

    text = f"📚 <b>Ваша медиабиблиотека</b> (Страница {page}):\nВыберите материал для просмотра деталей или управления:"
    kb = library_keyboard(
        current_items,
        page=page,
        has_next=has_next,
        webapp_url=settings.WEBAPP_URL or None,
    )
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@router.message(Command("collections"))
async def cmd_collections(
    message: types.Message,
    db_user: User,
    repo: Repository,
) -> None:
    """Handle /collections command."""
    collections = await repo.get_user_collections(user_id=db_user.id)

    if not collections:
        await message.answer(
            "📁 <b>У вас пока нет коллекций.</b>\n\n"
            "Вы можете создать коллекцию при сохранении любого материала по кнопке <code>[📁 В коллекцию]</code>!",
            parse_mode="HTML",
        )
        return

    lines = ["📁 <b>Ваши коллекции:</b>\n"]
    for col in collections:
        lines.append(f"• <b>{col.name}</b>")

    lines.append("\n<i>Используйте кнопку [📁 В коллекцию] под любым сохранённым постом для сортировки.</i>")
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("stats"))
async def cmd_stats(
    message: types.Message,
    db_user: User,
    repo: Repository,
) -> None:
    """Handle /stats command."""
    stats = await repo.get_user_stats(user_id=db_user.id)
    total_items = stats["total_items"]
    total_mb = stats["total_bytes"] / (1024 * 1024)
    total_cols = stats["total_collections"]
    platforms = stats["platforms"]

    platform_icons = {
        "instagram": "📸 Instagram",
        "tiktok": "🎵 TikTok",
        "youtube": "▶️ YouTube",
        "youtube_shorts": "🩳 YouTube Shorts",
        "twitter": "🐦 X / Twitter",
        "pinterest": "📌 Pinterest",
        "linkedin": "💼 LinkedIn",
        "dribbble": "🏀 Dribbble",
        "cosmos": "✨ Cosmos",
        "telegram": "✈️ Telegram",
        "direct": "🌐 Прямые ссылки",
    }

    platform_lines = []
    for plat, count in sorted(platforms.items(), key=lambda x: x[1], reverse=True):
        label = platform_icons.get(plat, f"📦 {plat.title()}")
        platform_lines.append(f"  • {label}: <b>{count}</b>")

    platforms_str = "\n".join(platform_lines) if platform_lines else "  • Пока нет данных"

    text = (
        "📊 <b>Статистика вашей медиатеки:</b>\n\n"
        f"📦 Всего материалов: <b>{total_items}</b>\n"
        f"💾 Занято места: <b>{total_mb:.2f} МБ</b>\n"
        f"📁 Коллекций: <b>{total_cols}</b>\n\n"
        f"<b>По источникам:</b>\n{platforms_str}"
    )
    await message.answer(text, parse_mode="HTML")


@router.message(Command("del"))
async def cmd_del(
    message: types.Message,
    db_user: User,
    repo: Repository,
) -> None:
    """Soft-delete a saved item when sent as a reply to its chat message."""
    reply = message.reply_to_message
    if not reply:
        await message.reply(
            "↩️ Отправьте <code>/del</code> ответом на сообщение с сохранённым материалом.",
            parse_mode="HTML",
        )
        return

    item = await repo.find_item_by_chat_message_id(
        user_id=db_user.id,
        chat_id=message.chat.id,
        message_id=reply.message_id,
    )
    if not item:
        await message.reply(
            "🔍 Не нашёл материал, связанный с этим сообщением (возможно, он уже удалён).",
            parse_mode="HTML",
        )
        return

    await repo.soft_delete_item(item_id=item.id, user_id=db_user.id, source="bot")
    title = (item.title or "Без названия").strip()[:60]
    await message.reply(
        f"🗑 <b>«{title}»</b> перемещён в корзину.\n"
        f"<i>Восстановить можно в веб-приложении в течение {settings.PURGE_AFTER_DAYS} дней.</i>",
        parse_mode="HTML",
    )
