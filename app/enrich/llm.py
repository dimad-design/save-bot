from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from loguru import logger

from app.config import settings
from app.db.models import FIXED_ITEM_TYPES


SYSTEM_PROMPT = f"""You organize a personal bookmark and visual media library.
Given metadata about a saved item (URL, platform, title, description, Open Graph / GitHub info, and optional user comment/hashtags), return a strict JSON object with:
- "title": concise, clean human-readable title (max 120 chars, keep original language or English/Russian as appropriate)
- "summary": 1-2 sentence useful summary (max 280 chars) describing what this is and why it's interesting
- "item_type": EXACTLY one of {list(FIXED_ITEM_TYPES)}
  - "repo": GitHub/GitLab code repository or open-source library
  - "inspiration": visual design, UI/UX, motion, photography, art, Dribbble/Cosmos/Pinterest/Instagram visual refs
  - "tool": app, SaaS, CLI utility, plugin, web tool, AI service
  - "article": blog post, essay, guide, documentation, thread
  - "video": YouTube/TikTok/Reels/tutorial/talk video
  - "read-later": general link or document saved for later reading
- "tags": array of 3 to 5 short lowercase tags (no '#', single words or kebab-case, e.g. ["design-system", "typography", "ios", "motion"])

CRITICAL RULE: If the user supplied #hashtags or a comment, treat the user's intent as highest priority over everything else.
Return ONLY valid JSON."""


@dataclass
class EnrichmentResult:
    title: Optional[str] = None
    summary: Optional[str] = None
    item_type: Optional[str] = None
    tags: List[str] = field(default_factory=list)


def _merge_user_overrides(
    result: EnrichmentResult,
    user_hashtags: List[str],
) -> EnrichmentResult:
    """Ensure user's explicit hashtags take priority over LLM choices."""
    # If any user hashtag matches a fixed item_type, override item_type
    for tag in user_hashtags:
        if tag in FIXED_ITEM_TYPES:
            result.item_type = tag
            break

    # Validate item_type
    if result.item_type not in FIXED_ITEM_TYPES:
        result.item_type = None

    # Put user hashtags first, then LLM tags (deduped)
    merged_tags: List[str] = []
    for raw in list(user_hashtags) + list(result.tags):
        clean = str(raw).strip().lstrip("#").lower()
        if clean and clean not in merged_tags:
            merged_tags.append(clean)
    result.tags = merged_tags[:8]
    return result


async def enrich_with_deepseek(
    *,
    title: Optional[str],
    description: Optional[str],
    source_url: Optional[str],
    source_platform: Optional[str],
    current_item_type: Optional[str],
    extra_meta: Optional[Dict[str, Any]] = None,
    user_hashtags: Optional[List[str]] = None,
    user_note: Optional[str] = None,
) -> Optional[EnrichmentResult]:
    """Call DeepSeek (OpenAI-compatible JSON mode) to classify and summarize an item."""
    if not settings.DEEPSEEK_API_KEY:
        return None

    try:
        from openai import AsyncOpenAI
    except ImportError:
        logger.warning("openai package not installed; skipping DeepSeek enrichment.")
        return None

    hashtags = user_hashtags or []
    context_payload = {
        "source_url": source_url,
        "source_platform": source_platform,
        "current_type": current_item_type,
        "title": title,
        "description": (description or "")[:1000],
        "extra_meta": extra_meta or {},
        "user_hashtags": hashtags,
        "user_note": user_note or "",
    }

    client = AsyncOpenAI(
        api_key=settings.DEEPSEEK_API_KEY,
        base_url=settings.DEEPSEEK_BASE_URL,
    )

    try:
        resp = await client.chat.completions.create(
            model=settings.DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(context_payload, ensure_ascii=False)},
            ],
            response_format={"type": "json_object"},
            temperature=0.2,
            max_tokens=400,
        )
        content = resp.choices[0].message.content or "{}"
        parsed = json.loads(content)
        result = EnrichmentResult(
            title=(parsed.get("title") or "").strip()[:500] or None,
            summary=(parsed.get("summary") or "").strip()[:1000] or None,
            item_type=(parsed.get("item_type") or "").strip().lower() or None,
            tags=parsed.get("tags") if isinstance(parsed.get("tags"), list) else [],
        )
        return _merge_user_overrides(result, hashtags)
    except Exception as err:
        logger.warning(f"DeepSeek enrichment failed: {err}")
        return None
    finally:
        await client.close()
