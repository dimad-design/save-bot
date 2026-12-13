from __future__ import annotations

from typing import Optional
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import FIXED_ITEM_TYPES, Item
from app.db.repository import Repository
from app.enrich.embeddings import build_embedding_text, generate_embedding
from app.enrich.llm import enrich_with_deepseek
from app.enrich.metadata import extract_user_hashtags, extract_user_note, fetch_url_metadata


def infer_default_item_type(item: Item, user_hashtags: list[str], extra_meta: dict) -> str:
    """Fallback heuristic item_type when DeepSeek is disabled or unavailable."""
    for tag in user_hashtags:
        if tag in FIXED_ITEM_TYPES:
            return tag
    if extra_meta.get("github"):
        return "repo"
    if item.item_type in FIXED_ITEM_TYPES:
        return item.item_type
    if item.source_platform in ("dribbble", "cosmos", "pinterest", "instagram"):
        return "inspiration"
    if item.item_type == "video" or item.source_platform in ("youtube", "youtube_shorts", "tiktok"):
        return "video"
    if item.item_type == "photo":
        return "inspiration"
    return "read-later"


async def enrich_item(
    session: AsyncSession,
    item: Item,
    user_text: Optional[str] = None,
    run_llm: bool = True,
    run_embedding: bool = True,
    record_update_event: bool = False,
    event_source: str = "sync",
) -> Item:
    """
    Enrich an Item with:
    1. User hashtags & note from Telegram message (highest priority)
    2. OG tags / GitHub repo metadata
    3. DeepSeek title, summary, item_type, tags
    4. Cloudflare Workers AI bge-m3 embedding (if configured)
    """
    repo = Repository(session)
    user_hashtags = extract_user_hashtags(user_text)
    user_note = extract_user_note(user_text)

    extra_meta = await fetch_url_metadata(item.source_url)
    if extra_meta:
        merged_meta = dict(item.meta_info or {})
        merged_meta.update(extra_meta)
        if user_note:
            merged_meta["user_note"] = user_note
        item.meta_info = merged_meta
    elif user_note:
        merged_meta = dict(item.meta_info or {})
        merged_meta["user_note"] = user_note
        item.meta_info = merged_meta

    tags_to_set: list[str] = list(user_hashtags)

    if run_llm:
        llm_res = await enrich_with_deepseek(
            title=item.title,
            description=item.description,
            source_url=item.source_url,
            source_platform=item.source_platform,
            current_item_type=item.item_type,
            extra_meta=extra_meta,
            user_hashtags=user_hashtags,
            user_note=user_note,
        )
        if llm_res:
            if llm_res.title:
                item.title = llm_res.title
            if llm_res.summary:
                item.summary = llm_res.summary
            if llm_res.item_type:
                item.item_type = llm_res.item_type
            else:
                item.item_type = infer_default_item_type(item, user_hashtags, extra_meta)
            tags_to_set = llm_res.tags
            item.status = "enriched"
        else:
            item.item_type = infer_default_item_type(item, user_hashtags, extra_meta)
    else:
        item.item_type = infer_default_item_type(item, user_hashtags, extra_meta)

    if tags_to_set:
        await repo.set_item_tags(item=item, user_id=item.user_id, tag_names=tags_to_set)

    if run_embedding:
        emb_text = build_embedding_text(
            title=item.title,
            summary=item.summary,
            tags=tags_to_set or (item.tags_text.split() if item.tags_text else []),
            description=item.description,
            source_url=item.source_url,
        )
        vector = await generate_embedding(emb_text)
        if vector:
            item.embedding = vector

    await session.flush()

    if record_update_event:
        await repo.record_event(
            item_id=item.id,
            action="updated",
            source=event_source,
            payload={
                "enriched": True,
                "item_type": item.item_type,
                "tags": tags_to_set,
                "has_embedding": item.embedding is not None,
            },
        )

    logger.debug(f"Enriched item {item.id}: type={item.item_type}, tags={tags_to_set}")
    return item
