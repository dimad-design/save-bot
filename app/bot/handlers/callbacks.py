from __future__ import annotations

from aiogram import Router, types, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SHELVES, Capture, Item, User
from app.db.repository import Repository
from app.storage import get_storage_provider
from app.bot.reply import (
    capture_keyboard,
    capture_summary,
    fix_list_keyboard,
    item_card,
    item_keyboard,
    shelves_keyboard,
)
from app.capture.shelves import SHELF_LABELS
from app.bot.keyboards.inline import (
    collections_selection_keyboard,
    confirm_delete_keyboard,
    item_actions_keyboard,
    library_keyboard,
)

router = Router(name="callbacks")


class CreateCollectionFSM(StatesGroup):
    waiting_for_name = State()


@router.callback_query(F.data.startswith("col_add:"))
async def cb_col_add(
    callback: types.CallbackQuery,
    db_user: User,
    repo: Repository,
) -> None:
    """Show collections list to add the item into."""
    item_id = callback.data.split(":", 1)[1]
    collections = await repo.get_user_collections(user_id=db_user.id)

    kb = collections_selection_keyboard(item_id=item_id, collections=collections)
    await callback.message.edit_reply_markup(reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("col_pick:"))
async def cb_col_pick(
    callback: types.CallbackQuery,
    repo: Repository,
) -> None:
    """Add item to selected collection."""
    parts = callback.data.split(":")
    item_id = parts[1]
    col_id = parts[2]

    added = await repo.add_item_to_collection(item_id=item_id, collection_id=col_id)
    if added:
        await callback.answer("✅ Добавлено в коллекцию!", show_alert=True)
    else:
        await callback.answer("Уже находится в этой коллекции.", show_alert=False)

    await callback.message.edit_reply_markup(reply_markup=item_actions_keyboard(item_id))


@router.callback_query(F.data.startswith("col_new:"))
async def cb_col_new(
    callback: types.CallbackQuery,
    state: FSMContext,
) -> None:
    """Start FSM for creating a new collection."""
    item_id = callback.data.split(":", 1)[1]
    await state.set_state(CreateCollectionFSM.waiting_for_name)
    await state.update_data(item_id=item_id, message_id=callback.message.message_id)

    await callback.message.reply(
        "📝 Введите название для новой коллекции:",
        reply_markup=types.ForceReply(selective=True),
    )
    await callback.answer()


@router.message(CreateCollectionFSM.waiting_for_name)
async def fsm_receive_collection_name(
    message: types.Message,
    state: FSMContext,
    db_user: User,
    repo: Repository,
) -> None:
    """Receive collection name, create it, and attach item."""
    name = message.text.strip()
    if not name:
        await message.reply("Название не может быть пустым. Попробуйте еще раз:")
        return

    data = await state.get_data()
    item_id = data.get("item_id")
    await state.clear()

    collection = await repo.get_or_create_collection(user_id=db_user.id, name=name)
    if item_id:
        await repo.add_item_to_collection(item_id=item_id, collection_id=collection.id)
        await message.reply(
            f"🎉 Коллекция <b>«{name}»</b> создана, и материал добавлен в неё!",
            parse_mode="HTML",
        )
    else:
        await message.reply(f"🎉 Коллекция <b>«{name}»</b> успешно создана!", parse_mode="HTML")


@router.callback_query(F.data.startswith("del_item:"))
async def cb_del_item(callback: types.CallbackQuery) -> None:
    """Ask for confirmation before deleting item."""
    item_id = callback.data.split(":", 1)[1]
    await callback.message.edit_reply_markup(reply_markup=confirm_delete_keyboard(item_id))
    await callback.answer()


@router.callback_query(F.data.startswith("del_cancel:"))
async def cb_del_cancel(callback: types.CallbackQuery) -> None:
    """Cancel deletion and restore item action keyboard."""
    item_id = callback.data.split(":", 1)[1]
    await callback.message.edit_reply_markup(reply_markup=item_actions_keyboard(item_id))
    await callback.answer()


@router.callback_query(F.data.startswith("del_confirm:"))
async def cb_del_confirm(
    callback: types.CallbackQuery,
    db_user: User,
    repo: Repository,
) -> None:
    """Confirm and perform item deletion."""
    item_id = callback.data.split(":", 1)[1]
    item = await repo.get_item_by_id(item_id=item_id, user_id=db_user.id)

    if not item:
        await callback.answer("Пост не найден или уже удалён.", show_alert=True)
        try:
            await callback.message.delete()
        except Exception:
            pass
        return

    raw_title = (item.title or "Без названия").strip().replace("\n", " ")
    short_title = raw_title[:45] + "..." if len(raw_title) > 45 else raw_title
    short_title = short_title.strip('"').strip('“').strip('”')

    # Soft delete in DB + append 'deleted' event (R2 files purged after retention window)
    await repo.soft_delete_item(item_id=item.id, user_id=db_user.id, source="bot")

    # Collection summary: keep the message and re-render it without the deleted item
    if item.capture_id and callback.message:
        capture = await repo.session.get(Capture, item.capture_id)
        if capture and len((capture.result or {}).get("item_ids") or []) > 1:
            await _refresh_capture_message(callback, repo, capture)
            await callback.answer(f"🗑 «{short_title}» перемещён в корзину (30 дн.).", show_alert=False)
            return

    # Delete all associated messages from the Telegram chat (user's link, bot's card, media files)
    meta = dict(item.meta_info or {})
    chat_message_ids = set(meta.get("chat_message_ids", []))
    if callback.message:
        chat_message_ids.add(callback.message.message_id)

    chat_id = meta.get("chat_id") or (callback.message.chat.id if callback.message else None)

    if chat_id and chat_message_ids:
        for msg_id in chat_message_ids:
            try:
                await callback.bot.delete_message(chat_id=chat_id, message_id=msg_id)
            except Exception as del_err:
                logger.debug(f"Could not delete message {msg_id} in chat {chat_id}: {del_err}")

    await callback.answer(f"🗑 Пост «{short_title}» перемещён в корзину (30 дн.).", show_alert=False)


@router.callback_query(F.data.startswith("view_item:"))
async def cb_view_item(
    callback: types.CallbackQuery,
    db_user: User,
    repo: Repository,
) -> None:
    """View details of an item from the library."""
    item_id = callback.data.split(":", 1)[1]
    item = await repo.get_item_by_id(item_id=item_id, user_id=db_user.id)

    if not item:
        await callback.answer("Материал не найден.", show_alert=True)
        return

    type_labels = {
        "photo": "🖼 Фото",
        "video": "🎬 Видео",
        "document": "📄 Документ",
        "audio": "🎵 Аудио",
    }
    label = type_labels.get(item.item_type, "📦 Материал")
    size_mb = item.file_size / (1024 * 1024)
    cols_str = ", ".join(c.name for c in item.collections) or "Без коллекции"
    created = item.created_at.strftime("%d.%m.%Y %H:%M")

    text = (
        f"{label}: <b>{item.title or 'Без названия'}</b>\n\n"
        f"📅 Добавлено: {created}\n"
        f"💾 Размер: {size_mb:.2f} МБ\n"
        f"📁 Коллекции: <i>{cols_str}</i>\n"
        f"🔗 Источник: {item.source_platform.title()}"
    )

    await callback.message.answer(
        text,
        reply_markup=item_actions_keyboard(item.id),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("lib_page:"))
async def cb_lib_page(
    callback: types.CallbackQuery,
    db_user: User,
    repo: Repository,
) -> None:
    """Paginate library view."""
    page = int(callback.data.split(":", 1)[1])
    page_size = 6
    offset = (page - 1) * page_size

    items = await repo.get_user_items(user_id=db_user.id, limit=page_size + 1, offset=offset)
    has_next = len(items) > page_size
    current_items = items[:page_size]

    text = f"📚 <b>Ваша медиабиблиотека</b> (Страница {page}):"
    kb = library_keyboard(current_items, page=page, has_next=has_next)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "dismiss")
async def cb_dismiss(callback: types.CallbackQuery) -> None:
    """Dismiss popup / keyboard."""
    await callback.message.delete()
    await callback.answer()


@router.callback_query(F.data == "noop")
async def cb_noop(callback: types.CallbackQuery) -> None:
    """No operation."""
    await callback.answer()


# ---------- Shelves ----------

async def _capture_items(repo: Repository, capture: Capture) -> tuple[list[Item], list[Item]]:
    result = capture.result or {}
    new_items: list[Item] = []
    for iid in result.get("item_ids") or []:
        it = await repo.session.get(Item, iid)
        if it is not None and it.deleted_at is None:
            new_items.append(it)
    dups: list[Item] = []
    for iid in result.get("duplicate_ids") or []:
        it = await repo.session.get(Item, iid)
        if it is not None and it.deleted_at is None:
            dups.append(it)
    return new_items, dups


async def _refresh_capture_message(callback: types.CallbackQuery, repo: Repository, capture: Capture) -> None:
    new_items, dups = await _capture_items(repo, capture)
    if not new_items and not dups:
        try:
            await callback.message.delete()
        except Exception:
            pass
        return
    try:
        await callback.message.edit_text(
            capture_summary(new_items, dups), parse_mode="HTML",
            reply_markup=capture_keyboard(capture.id), disable_web_page_preview=True,
        )
    except Exception as err:
        logger.debug(f"Could not refresh capture message: {err}")


def _is_collection_message(item: Item, capture: Capture | None) -> bool:
    return bool(capture and len((capture.result or {}).get("item_ids") or []) > 1)


@router.callback_query(F.data.startswith("fix:"))
async def cb_fix(callback: types.CallbackQuery, db_user: User, repo: Repository) -> None:
    capture_id = callback.data.split(":", 1)[1]
    capture = await repo.session.get(Capture, capture_id)
    if not capture or capture.user_id != db_user.id:
        await callback.answer("Не нашёл это сообщение в библиотеке.", show_alert=True)
        return
    new_items, _ = await _capture_items(repo, capture)
    await callback.message.edit_reply_markup(reply_markup=fix_list_keyboard(new_items, capture.id))
    await callback.answer("Выбери, что переложить")


@router.callback_query(F.data.startswith("fix_done:"))
async def cb_fix_done(callback: types.CallbackQuery) -> None:
    capture_id = callback.data.split(":", 1)[1]
    await callback.message.edit_reply_markup(reply_markup=capture_keyboard(capture_id))
    await callback.answer()


@router.callback_query(F.data.startswith("shelf_menu:"))
async def cb_shelf_menu(callback: types.CallbackQuery, db_user: User, repo: Repository) -> None:
    item_id = callback.data.split(":", 1)[1]
    item = await repo.get_item_by_id(item_id=item_id, user_id=db_user.id)
    if not item:
        await callback.answer("Материал не найден.", show_alert=True)
        return
    await callback.message.edit_reply_markup(reply_markup=shelves_keyboard(item.id, item.item_type))
    await callback.answer(f"Сейчас: {SHELF_LABELS.get(item.item_type, item.item_type)}")


@router.callback_query(F.data.startswith("shelf_back:"))
async def cb_shelf_back(callback: types.CallbackQuery, db_user: User, repo: Repository) -> None:
    item_id = callback.data.split(":", 1)[1]
    item = await repo.get_item_by_id(item_id=item_id, user_id=db_user.id)
    capture = await repo.session.get(Capture, item.capture_id) if item and item.capture_id else None
    if item and _is_collection_message(item, capture):
        new_items, _ = await _capture_items(repo, capture)
        await callback.message.edit_reply_markup(reply_markup=fix_list_keyboard(new_items, capture.id))
    else:
        await callback.message.edit_reply_markup(reply_markup=item_keyboard(item_id))
    await callback.answer()


@router.callback_query(F.data.startswith("shelf_set:"))
async def cb_shelf_set(callback: types.CallbackQuery, db_user: User, repo: Repository) -> None:
    _, item_id, shelf = callback.data.split(":", 2)
    if shelf not in SHELVES:
        await callback.answer("Неизвестная полка.", show_alert=True)
        return
    item = await repo.get_item_by_id(item_id=item_id, user_id=db_user.id)
    if not item:
        await callback.answer("Материал не найден.", show_alert=True)
        return
    old = item.item_type
    item.item_type = shelf
    item.needs_review = False
    await repo.record_event(item_id=item.id, action="updated", source="bot",
                            payload={"item_type": shelf, "previous_item_type": old})
    await repo.session.flush()

    capture = await repo.session.get(Capture, item.capture_id) if item.capture_id else None
    if _is_collection_message(item, capture):
        new_items, dups = await _capture_items(repo, capture)
        try:
            await callback.message.edit_text(
                capture_summary(new_items, dups), parse_mode="HTML",
                reply_markup=fix_list_keyboard(new_items, capture.id), disable_web_page_preview=True,
            )
        except Exception as err:
            logger.debug(f"Could not refresh capture message: {err}")
    else:
        try:
            if callback.message.caption is not None:
                await callback.message.edit_caption(caption=item_card(item, limit=1024), parse_mode="HTML",
                                                    reply_markup=item_keyboard(item.id))
            else:
                await callback.message.edit_text(item_card(item), parse_mode="HTML",
                                                 reply_markup=item_keyboard(item.id), disable_web_page_preview=True)
        except Exception as err:
            logger.debug(f"Could not refresh item card: {err}")
    await callback.answer(f"Переложил в «{SHELF_LABELS[shelf]}»")
