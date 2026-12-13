from __future__ import annotations

from typing import List, Optional, Sequence
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.db.models import Collection, Item


def webapp_open_keyboard(webapp_url: str) -> InlineKeyboardMarkup:
    """Single button that opens the private Telegram Mini App."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="📱 Открыть библиотеку",
            web_app=WebAppInfo(url=webapp_url),
        )
    )
    return builder.as_markup()


def item_actions_keyboard(item_id: str) -> InlineKeyboardMarkup:
    """Action buttons attached to a newly saved or viewed item."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📁 В коллекцию", callback_data=f"col_add:{item_id}"),
        InlineKeyboardButton(text="🗑 Удалить", callback_data=f"del_item:{item_id}"),
    )
    return builder.as_markup()


def collections_selection_keyboard(
    item_id: str,
    collections: Sequence[Collection],
) -> InlineKeyboardMarkup:
    """List user's collections to add the item into."""
    builder = InlineKeyboardBuilder()
    for col in collections:
        builder.row(
            InlineKeyboardButton(
                text=f"📁 {col.name}",
                callback_data=f"col_pick:{item_id}:{col.id}",
            )
        )
    builder.row(
        InlineKeyboardButton(text="➕ Новая коллекция", callback_data=f"col_new:{item_id}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data=f"dismiss"),
    )
    return builder.as_markup()


def library_keyboard(
    items: Sequence[Item],
    page: int = 1,
    has_next: bool = False,
    webapp_url: Optional[str] = None,
) -> InlineKeyboardMarkup:
    """Library viewer keyboard with item buttons and pagination."""
    builder = InlineKeyboardBuilder()
    if webapp_url:
        builder.row(
            InlineKeyboardButton(
                text="📱 Открыть библиотеку",
                web_app=WebAppInfo(url=webapp_url),
            )
        )
    for item in items:
        badge = {
            "repo": "🐙",
            "inspiration": "✨",
            "tool": "🛠",
            "article": "📰",
            "video": "🎬",
            "read-later": "🔖",
            "photo": "🖼",
            "document": "📄",
            "audio": "🎵",
        }.get(item.item_type, "📦")
        title = item.title or "Без названия"
        if len(title) > 30:
            title = title[:27] + "..."
        builder.row(
            InlineKeyboardButton(
                text=f"{badge} {title}",
                callback_data=f"view_item:{item.id}",
            )
        )

    # Navigation row
    nav_buttons: List[InlineKeyboardButton] = []
    if page > 1:
        nav_buttons.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"lib_page:{page - 1}"))
    nav_buttons.append(InlineKeyboardButton(text=f"Стр. {page}", callback_data="noop"))
    if has_next:
        nav_buttons.append(InlineKeyboardButton(text="Вперед ➡️", callback_data=f"lib_page:{page + 1}"))

    if nav_buttons:
        builder.row(*nav_buttons)

    return builder.as_markup()


def confirm_delete_keyboard(item_id: str) -> InlineKeyboardMarkup:
    """Confirmation before deleting an item."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="⚠️ Да, удалить", callback_data=f"del_confirm:{item_id}"),
        InlineKeyboardButton(text="Отмена", callback_data=f"del_cancel:{item_id}"),
    )
    return builder.as_markup()
