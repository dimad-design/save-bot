from __future__ import annotations

from typing import Any, Dict, Optional
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.capture.shelves import guess_shelf, shelf_from_hashtags, to_shelf
from app.db.models import Item
from app.db.repository import Repository
from app.enrich.embeddings import build_embedding_text, generate_embedding
from app.enrich.llm import enrich_with_deepseek
from app.enrich.metadata import extract_user_hashtags, extract_user_note, fetch_url_metadata

LOW_CONFIDENCE = 0.6


def infer_default_item_type(item: Item, user_hashtags: list[str], extra_meta: dict) -> str:
    """Rule-based shelf when DeepSeek is disabled or unavailable."""
    forced = shelf_from_hashtags(user_hashtags)
    if forced:
        return forced
    media_kind = (item.meta_info or {}).get("media_kind")
    if not media_kind and item.storage_key and (item.mime_type or "").startswith(("image/", "video/")):
        media_kind = "photo"
    return guess_shelf(item.source_url, extra_meta, media_kind=media_kind)


async def enrich_item(
    session: AsyncSession,
    item: Item,
    user_text: Optional[str] = None,
    run_llm: bool = True,
    run_embedding: bool = True,
    record_update_event: bool = False,
    event_source: str = "sync",
    extra_meta: Optional[Dict[str, Any]] = None,
    shelf_hint: Optional[str] = None,
) -> Item:
    """
    Put one resource on a shelf and describe it:
    1. User hashtags & note (highest priority)
    2. OG tags / GitHub repo metadata (prefetched or fetched here)
    3. DeepSeek title, summary, shelf, topic tags (+ confidence -> needs_review)
    4. Cloudflare Workers AI bge-m3 embedding (if configured)
    """
    repo = Repository(session)
    user_hashtags = extract_user_hashtags(user_text)
    user_note = extract_user_note(user_text)

    if extra_meta is None:
        extra_meta = await fetch_url_metadata(item.source_url)
    merged_meta = dict(item.meta_info or {})
    if extra_meta:
        merged_meta.update(extra_meta)
    if user_note:
        merged_meta["user_note"] = user_note
    item.meta_info = merged_meta

    hint = to_shelf(shelf_hint) or to_shelf(item.item_type)
    tags_to_set: list[str] = [t for t in user_hashtags if not shelf_from_hashtags([t])]
    llm_res = None
    if run_llm:
        llm_res = await enrich_with_deepseek(
            title=item.title,
            description=item.description,
            source_url=item.source_url,
            source_platform=item.source_platform,
            current_item_type=hint,
            extra_meta=extra_meta,
            user_hashtags=user_hashtags,
            user_note=user_note,
        )

    if llm_res:
        if llm_res.title:
            item.title = llm_res.title
        if llm_res.summary:
            item.summary = llm_res.summary
        item.item_type = llm_res.item_type or hint or infer_default_item_type(item, user_hashtags, extra_meta)
        tags_to_set = llm_res.tags
        if llm_res.confidence < LOW_CONFIDENCE:
            item.needs_review = True
        item.status = "enriched"
    else:
        forced = shelf_from_hashtags(user_hashtags)
        item.item_type = forced or hint or infer_default_item_type(item, user_hashtags, extra_meta)
        gh = (extra_meta or {}).get("github") or {}
        og = (extra_meta or {}).get("og") or {}
        if not item.title:
            item.title = gh.get("full_name") or og.get("og_title")
        if not item.summary:
            item.summary = gh.get("description") or og.get("og_description")
        if not tags_to_set and gh.get("topics"):
            tags_to_set = list(gh["topics"])[:5]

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

    logger.debug(f"Enriched item {item.id}: shelf={item.item_type}, tags={tags_to_set}")
    return item
