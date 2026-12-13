from __future__ import annotations

from typing import List, Optional
import httpx
from loguru import logger

from app.config import settings


def build_embedding_text(
    *,
    title: Optional[str],
    summary: Optional[str],
    tags: Optional[List[str]],
    description: Optional[str],
    source_url: Optional[str] = None,
) -> str:
    """Build concise text representation for bge-m3 semantic embedding."""
    parts = [
        (title or "").strip(),
        (summary or "").strip(),
        " ".join(tags or []).strip(),
        (description or "").strip()[:800],
        (source_url or "").strip(),
    ]
    return "\n".join(p for p in parts if p).strip()


async def generate_embedding(text: str, timeout: float = 20.0) -> Optional[List[float]]:
    """
    Generate a 1024-dim embedding using Cloudflare Workers AI (@cf/baai/bge-m3).
    Returns None if CF_ACCOUNT_ID / CF_AI_TOKEN are not configured.
    """
    if not settings.CF_ACCOUNT_ID or not settings.CF_AI_TOKEN:
        return None
    clean_text = text.strip()
    if not clean_text:
        return None

    url = (
        f"https://api.cloudflare.com/client/v4/accounts/"
        f"{settings.CF_ACCOUNT_ID}/ai/run/{settings.CF_EMBEDDING_MODEL}"
    )
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {settings.CF_AI_TOKEN}",
                    "Content-Type": "application/json",
                },
                json={"text": [clean_text[:4000]]},
            )
            resp.raise_for_status()
            payload = resp.json()
            # Workers AI returns {"result": {"shape": [1, 1024], "data": [[...]]}, "success": true}
            data = payload.get("result", {}).get("data")
            if isinstance(data, list) and data and isinstance(data[0], list):
                return [float(x) for x in data[0]]
            return None
    except Exception as err:
        logger.warning(f"Cloudflare Workers AI embedding failed: {err}")
        return None
