"""Bot replies for captures: one card for a single resource, a short summary for collections."""
from __future__ import annotations

import html as html_lib
from typing import List, Optional

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.capture.shelves import SHELF_ICONS, SHELF_LABELS, format_counts
from app.config import settings
from app.db.models import SHELVES, Item

CAPTION_LIMIT = 1024
TEXT_LIMIT = 4096


def _esc(value: Optional[str]) -> str:
    return html_lib.escape(value or "")


def _cut(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def item_line(item: Item) -> str:
    icon = SHELF_ICONS.get(item.item_type, "📦")
    title = _cut(item.title or item.source_url or "Без названия", 70)
    mark = " ⚠️" if item.needs_review else ""
    return f"{icon} {_esc(title)}{mark}"


def item_card(item: Item, limit: int = TEXT_LIMIT) -> str:
    icon = SHELF_ICONS.get(item.item_type, "📦")
    label = SHELF_LABELS.get(item.item_type, item.item_type)
    title = _cut(item.title or item.source_url or "Без названия", 120)
    lines = [f"{icon} <b>{_esc(label)}</b> · {_esc(title)}"]
    body = item.summary or (item.description if item.item_type != "prompt" else None)
    if item.item_type == "prompt" and item.description:
        lines.append(f"<code>{_esc(_cut(item.description, 600))}</code>")
    elif body:
        lines.append(_esc(_cut(body, 400)))
    if item.tags_text:
        lines.append(" ".join(f"#{t.replace('-', '_')}" for t in item.tags_text.split()[:5]))
    if item.needs_review:
        lines.append("⚠️ <i>Агент не уверен — проверь полку</i>")
    return _cut("\n".join(lines), limit)


def capture_summary(new_items: List[Item], duplicates: List[Item], restored: Optional[List[Item]] = None) -> str:
    restored_ids = {i.id for i in restored or []}
    if not new_items and duplicates:
        head = "♻️ <b>Уже в библиотеке</b>"
        if restored_ids:
            head += "\n📤 Вернул из архива: " + str(len(restored_ids))
        return "\n".join([head, ""] + [item_line(i) for i in duplicates[:15]])
    counts: dict = {}
    for it in new_items:
        counts[it.item_type] = counts.get(it.item_type, 0) + 1
    lines = [f"✅ <b>Разложил:</b> {format_counts(counts)}", ""]
    lines += [item_line(i) for i in new_items[:25]]
    if len(new_items) > 25:
        lines.append(f"…и ещё {len(new_items) - 25}")
    if duplicates:
        lines += ["", f"♻️ Уже были в библиотеке: {len(duplicates)}"]
        if restored_ids:
            lines.append(f"📤 Вернул из архива: {len(restored_ids)}")
    return _cut("\n".join(lines), TEXT_LIMIT)


def _open_button(builder: InlineKeyboardBuilder) -> None:
    if settings.WEBAPP_URL:
        builder.row(InlineKeyboardButton(text="📱 Открыть библиотеку", web_app=WebAppInfo(url=settings.WEBAPP_URL)))


def item_keyboard(item_id: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🗂 Полка", callback_data=f"shelf_menu:{item_id}"),
        InlineKeyboardButton(text="🗑 Удалить", callback_data=f"del_item:{item_id}"),
    )
    _open_button(builder)
    return builder.as_markup()


def capture_keyboard(capture_id: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="✏️ Исправить", callback_data=f"fix:{capture_id}"))
    _open_button(builder)
    return builder.as_markup()


def fix_list_keyboard(items: List[Item], capture_id: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for it in items[:40]:
        icon = SHELF_ICONS.get(it.item_type, "📦")
        builder.row(InlineKeyboardButton(text=f"{icon} {_cut(it.title or 'Без названия', 40)}", callback_data=f"shelf_menu:{it.id}"))
    builder.row(InlineKeyboardButton(text="⬅️ Готово", callback_data=f"fix_done:{capture_id}"))
    return builder.as_markup()


def shelves_keyboard(item_id: str, current: Optional[str]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    buttons = [
        InlineKeyboardButton(
            text=f"{'• ' if s == current else ''}{SHELF_ICONS[s]} {SHELF_LABELS[s]}",
            callback_data=f"shelf_set:{item_id}:{s}",
        )
        for s in SHELVES
    ]
    for i in range(0, len(buttons), 2):
        builder.row(*buttons[i:i + 2])
    builder.row(
        InlineKeyboardButton(text="🗑 Удалить", callback_data=f"del_item:{item_id}"),
        InlineKeyboardButton(text="⬅️ Назад", callback_data=f"shelf_back:{item_id}"),
    )
    return builder.as_markup()
