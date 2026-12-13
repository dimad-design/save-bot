from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from loguru import logger

from app.config import settings
from app.db.models import SHELVES

SHELF_GUIDE = """Shelves (pick the MOST SPECIFIC one; specific beats generic):
- "skill": something you INSTALL INTO an AI agent: agent skills (SKILL.md), Claude/Codex/Cursor plugins, MCP servers, agent rules/configs. Even if hosted on GitHub. A project that merely uses or is built with AI agents is NOT a skill (it is "repo" or "resource").
- "component": UI component libraries (shadcn, Aceternity, Magic UI...) and single UI components / snippets / animations to reuse in code. Even if hosted on GitHub.
- "prompt": a prompt text to reuse with an AI model.
- "repo": any other code repository (GitHub/GitLab).
- "media": a visual or video reference: image, video, Reel, Pinterest/Dribbble/Behance shot, moodboard.
- "read": article, blog post, essay, docs page, thread, social post whose value is the text.
- "resource": website, web app, SaaS, service, tool, dataset, course, font foundry — anything else useful."""

CLASSIFY_PROMPT = f"""You organize a personal library of links and references for a designer/developer.
Given metadata about ONE saved resource (URL, platform, title, description, Open Graph / GitHub info, optional user note/hashtags), return strict JSON:
- "title": short clean name (max 80 chars). For repos/tools use the product name, not the page boilerplate.
- "summary": 1-2 sentences, max 240 chars, in Russian: what it is and what it is useful for.
- "shelf": exactly one of {list(SHELVES)}
- "tags": 2-5 short lowercase topic tags in English, kebab-case (what it is ABOUT, e.g. "ai-agents", "typography", "motion", "3d", "landing-page"). Do not repeat the shelf name.
- "confidence": 0..1 how sure you are about the shelf.

{SHELF_GUIDE}

User hashtags / note have the highest priority. Return ONLY JSON."""

EXTRACT_PROMPT = f"""You receive one message the user saved to a personal library: plain link, social post (LinkedIn, X, Instagram, Telegram channel), forwarded collection of resources, or a prompt.
Split it into the separate resources worth saving. Return strict JSON:
{{
  "kind": "single" | "collection" | "prompt" | "note",
  "resources": [
    {{"url": "<one of the given urls or null>", "name": "<product / resource name>", "shelf": "<shelf>", "summary": "<1 sentence in Russian>"}}
  ],
  "prompts": [{{"title": "<short title>", "text": "<the full prompt text, copied verbatim>"}}],
  "skip_urls": ["<given urls that are noise: author profile, channel, subscribe/donate links, the post itself>"]
}}

Rules:
- Use ONLY urls from the given list; never invent urls. A resource clearly named in the text but without a url may have "url": null.
- Every given url is either in "resources" or in "skip_urls".
- "prompts": only real prompts meant to be pasted into an AI model, copied exactly. Otherwise [].
- kind="single" when the message is about one thing; "collection" for lists of several resources.

{SHELF_GUIDE}
Return ONLY JSON."""


@dataclass
class EnrichmentResult:
    title: Optional[str] = None
    summary: Optional[str] = None
    item_type: Optional[str] = None
    tags: List[str] = field(default_factory=list)
    confidence: float = 1.0


@dataclass
class ExtractedResource:
    url: Optional[str]
    name: Optional[str] = None
    shelf: Optional[str] = None
    summary: Optional[str] = None


@dataclass
class ExtractedPrompt:
    title: str
    text: str


@dataclass
class ExtractionResult:
    kind: str = "single"
    resources: List[ExtractedResource] = field(default_factory=list)
    prompts: List[ExtractedPrompt] = field(default_factory=list)
    skip_urls: List[str] = field(default_factory=list)


def llm_enabled() -> bool:
    return bool(settings.DEEPSEEK_API_KEY)


async def _chat_json(system: str, payload: Dict[str, Any], max_tokens: int) -> Optional[Dict[str, Any]]:
    if not llm_enabled():
        return None
    try:
        from openai import AsyncOpenAI
    except ImportError:
        logger.warning("openai package not installed; skipping DeepSeek.")
        return None

    client = AsyncOpenAI(api_key=settings.DEEPSEEK_API_KEY, base_url=settings.DEEPSEEK_BASE_URL)
    try:
        resp = await client.chat.completions.create(
            model=settings.DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            response_format={"type": "json_object"},
            temperature=0.2,
            max_tokens=max_tokens,
        )
        return json.loads(resp.choices[0].message.content or "{}")
    except Exception as err:
        logger.warning(f"DeepSeek call failed: {err}")
        return None
    finally:
        await client.close()


def _merge_user_overrides(result: EnrichmentResult, user_hashtags: List[str]) -> EnrichmentResult:
    """User's explicit hashtags win: a shelf hashtag forces the shelf; all hashtags go first in tags."""
    from app.capture.shelves import shelf_from_hashtags, to_shelf

    forced = shelf_from_hashtags(user_hashtags)
    if forced:
        result.item_type = forced
        result.confidence = 1.0
    else:
        result.item_type = to_shelf(result.item_type)

    merged: List[str] = []
    for raw in list(user_hashtags) + list(result.tags):
        clean = str(raw).strip().lstrip("#").lower()
        if clean and clean not in merged and clean not in SHELVES:
            merged.append(clean)
    result.tags = merged[:8]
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
    """Classify one resource onto a shelf, with title, summary and topic tags."""
    hashtags = user_hashtags or []
    parsed = await _chat_json(
        CLASSIFY_PROMPT,
        {
            "source_url": source_url,
            "source_platform": source_platform,
            "shelf_hint": current_item_type,
            "title": title,
            "description": (description or "")[:1500],
            "extra_meta": extra_meta or {},
            "user_hashtags": hashtags,
            "user_note": user_note or "",
        },
        max_tokens=400,
    )
    if parsed is None:
        return None
    try:
        conf = float(parsed.get("confidence", 1.0))
    except (TypeError, ValueError):
        conf = 1.0
    result = EnrichmentResult(
        title=(parsed.get("title") or "").strip()[:500] or None,
        summary=(parsed.get("summary") or "").strip()[:1000] or None,
        item_type=(parsed.get("shelf") or parsed.get("item_type") or "").strip().lower() or None,
        tags=parsed.get("tags") if isinstance(parsed.get("tags"), list) else [],
        confidence=max(0.0, min(1.0, conf)),
    )
    return _merge_user_overrides(result, hashtags)


async def extract_resources(
    *,
    text: str,
    urls: List[str],
    platform: Optional[str] = None,
    source_name: Optional[str] = None,
) -> Optional[ExtractionResult]:
    """Split one incoming message into resources and prompts. None when the LLM is unavailable."""
    from app.capture.shelves import to_shelf

    parsed = await _chat_json(
        EXTRACT_PROMPT,
        {"text": text[:8000], "urls": urls, "platform": platform, "forwarded_from": source_name},
        max_tokens=3000,
    )
    if parsed is None:
        return None

    allowed = set(urls)
    res = ExtractionResult(kind=str(parsed.get("kind") or "single"))
    for r in parsed.get("resources") or []:
        if not isinstance(r, dict):
            continue
        url = r.get("url") or None
        if url and url not in allowed:
            continue  # never trust invented urls
        name = (r.get("name") or "").strip() or None
        if not url and not name:
            continue
        res.resources.append(
            ExtractedResource(url=url, name=name, shelf=to_shelf(r.get("shelf")), summary=(r.get("summary") or None))
        )
    for p in parsed.get("prompts") or []:
        if isinstance(p, dict) and (p.get("text") or "").strip():
            res.prompts.append(ExtractedPrompt(title=(p.get("title") or "Промпт").strip()[:120], text=p["text"].strip()))
    res.skip_urls = [u for u in parsed.get("skip_urls") or [] if u in allowed]
    return res
