"""Shelf labels, user hashtag overrides and the no-LLM heuristic classifier."""
from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

from app.capture.urls import host_of
from app.db.models import LEGACY_TYPE_TO_SHELF, SHELVES

SHELF_LABELS: Dict[str, str] = {
    "repo": "Репо",
    "skill": "Скиллы",
    "prompt": "Промпты",
    "component": "Компоненты",
    "resource": "Ресурсы",
    "media": "Медиа",
    "read": "Читать",
}

SHELF_ICONS: Dict[str, str] = {
    "repo": "🐙",
    "skill": "🧩",
    "prompt": "💬",
    "component": "🧱",
    "resource": "🔗",
    "media": "🖼",
    "read": "📖",
}

# Russian forms for "N items" counters: (1, 2-4, 5+)
_SHELF_COUNT_FORMS: Dict[str, tuple[str, str, str]] = {
    "repo": ("репо", "репо", "репо"),
    "skill": ("скилл", "скилла", "скиллов"),
    "prompt": ("промпт", "промпта", "промптов"),
    "component": ("компонент", "компонента", "компонентов"),
    "resource": ("ресурс", "ресурса", "ресурсов"),
    "media": ("медиа", "медиа", "медиа"),
    "read": ("статья", "статьи", "статей"),
}

# User hashtags that force a shelf (highest priority)
HASHTAG_TO_SHELF: Dict[str, str] = {
    **{s: s for s in SHELVES},
    **LEGACY_TYPE_TO_SHELF,
    "репо": "repo", "репозиторий": "repo", "github": "repo",
    "скилл": "skill", "скиллы": "skill", "skills": "skill", "mcp": "skill", "плагин": "skill",
    "промпт": "prompt", "промпты": "prompt", "prompts": "prompt",
    "компонент": "component", "компоненты": "component", "components": "component", "ui": "component",
    "ресурс": "resource", "ресурсы": "resource", "tool": "resource", "инструмент": "resource", "сервис": "resource",
    "медиа": "media", "референс": "media", "реф": "media", "ref": "media", "картинка": "media", "видео": "media",
    "читать": "read", "статья": "read", "article": "read",
}

MEDIA_HOSTS = {
    "instagram.com", "tiktok.com", "youtube.com", "youtu.be", "pinterest.com", "pin.it", "dribbble.com",
    "cosmos.so", "behance.net", "vimeo.com", "savee.it", "are.na", "mobbin.com",
}
READ_HOSTS = {
    "medium.com", "substack.com", "habr.com", "dev.to", "vc.ru", "hashnode.dev", "linkedin.com",
    "x.com", "twitter.com", "threads.net", "news.ycombinator.com", "reddit.com",
}
COMPONENT_HOSTS = {
    "21st.dev", "ui.shadcn.com", "ui.aceternity.com", "magicui.design", "codepen.io", "uiverse.io",
    "reactbits.dev", "originui.com", "motion-primitives.com", "hyperui.dev", "skiper-ui.com", "cult-ui.com",
    "animata.design", "framer.university", "codesandbox.io",
}
SKILL_HOSTS = {"skills.sh", "smithery.ai", "mcp.so", "glama.ai", "mcpservers.org", "claudemarketplaces.com"}
PROMPT_HOSTS = {"promptbase.com", "prompthero.com", "flowgpt.com"}

SKILL_WORDS = ("skill", "mcp", "claude-code", "claude code", "agent-plugin", "claude-plugin", "codex-plugin", "cursor-rules")
COMPONENT_WORDS = (
    "component", "ui-kit", "ui kit", "shadcn", "design-system", "tailwind-ui", "react-ui", "ui-library",
    "animation-library", "framer-motion",
)


def shelf_from_hashtags(hashtags: Iterable[str]) -> Optional[str]:
    for tag in hashtags:
        shelf = HASHTAG_TO_SHELF.get(tag.lower().lstrip("#"))
        if shelf:
            return shelf
    return None


def to_shelf(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    value = value.strip().lower()
    if value in SHELVES:
        return value
    return LEGACY_TYPE_TO_SHELF.get(value)


def _host_in(host: str, hosts: set[str]) -> bool:
    return any(host == h or host.endswith("." + h) for h in hosts)


def guess_shelf(
    url: Optional[str],
    meta: Optional[Dict[str, Any]] = None,
    media_kind: Optional[str] = None,
) -> str:
    """Rule-based shelf when the LLM is off or failed. Specific shelves win over generic ones."""
    meta = meta or {}
    gh = meta.get("github") or {}
    host = host_of(url)

    if gh or host == "github.com":
        haystack = " ".join(
            [str(gh.get("full_name") or ""), str(gh.get("description") or ""), " ".join(gh.get("topics") or []), url or ""]
        ).lower()
        if any(w in haystack for w in SKILL_WORDS):
            return "skill"
        if any(w in haystack for w in COMPONENT_WORDS):
            return "component"
        return "repo"
    if _host_in(host, SKILL_HOSTS):
        return "skill"
    if _host_in(host, COMPONENT_HOSTS):
        return "component"
    if _host_in(host, PROMPT_HOSTS):
        return "prompt"
    if media_kind in ("photo", "video", "gallery", "animation") or _host_in(host, MEDIA_HOSTS):
        return "media"
    if _host_in(host, READ_HOSTS):
        return "read"
    if url and url.lower().split("?")[0].endswith((".pdf", ".md")):
        return "read"
    return "resource" if url else "read"


def plural_shelf(shelf: str, n: int) -> str:
    one, few, many = _SHELF_COUNT_FORMS.get(shelf, (shelf, shelf, shelf))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def format_counts(counts: Dict[str, int]) -> str:
    parts = [f"{counts[s]} {plural_shelf(s, counts[s])}" for s in SHELVES if counts.get(s)]
    return " · ".join(parts)
