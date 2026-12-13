"""URL helpers for captures: collect links from a Telegram message, normalize, filter noise."""
from __future__ import annotations

import re
from typing import Any, List, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from loguru import logger

URL_RE = re.compile(r"https?://[^\s<>\"'«»()\[\]]+", re.IGNORECASE)
TRAILING_PUNCT = ".,;:!?…)]}»\"'"

TRACKING_PARAMS = {
    "fbclid", "gclid", "igshid", "igsh", "si", "ref", "ref_src", "ref_url", "mc_cid", "mc_eid",
    "trk", "trackingid", "lipi", "s", "t", "utm_id", "feature", "rcm",
}

SHORTENER_HOSTS = {
    "lnkd.in", "t.co", "bit.ly", "goo.gl", "tinyurl.com", "buff.ly", "ow.ly", "dub.sh", "shorturl.at", "is.gd",
}

# Links that are almost never a resource worth saving on their own
_NOISE_PATTERNS = [
    re.compile(r"^https?://(www\.)?(t|telegram)\.me/[^/]+/?$", re.I),              # channel link
    re.compile(r"^https?://(www\.)?(t|telegram)\.me/(joinchat|\+)", re.I),         # invite
    re.compile(r"^https?://(www\.)?linkedin\.com/in/[^/]+/?$", re.I),              # profile
    re.compile(r"^https?://(www\.)?linkedin\.com/company/[^/]+/?$", re.I),
    re.compile(r"^https?://(www\.)?(twitter|x)\.com/[A-Za-z0-9_]+/?$", re.I),      # profile
    re.compile(r"^https?://(www\.)?instagram\.com/[A-Za-z0-9_.]+/?$", re.I),       # profile
    re.compile(r"^https?://(www\.)?linkedin\.com/feed/hashtag", re.I),
]


def _strip_trailing(url: str) -> str:
    while url and url[-1] in TRAILING_PUNCT:
        url = url[:-1]
    return url


def extract_urls_from_text(text: Optional[str]) -> List[str]:
    if not text:
        return []
    return [_strip_trailing(m.group(0)) for m in URL_RE.finditer(text)]


def _utf16_slice(text: str, offset: int, length: int) -> str:
    encoded = text.encode("utf-16-le")
    return encoded[offset * 2:(offset + length) * 2].decode("utf-16-le", errors="ignore")


def extract_message_urls(message: Any) -> List[str]:
    """All links of a Telegram message: visible URLs and hidden text links (entities), in order, deduped."""
    text = getattr(message, "text", None) or getattr(message, "caption", None) or ""
    entities = getattr(message, "entities", None) or getattr(message, "caption_entities", None) or []

    found: List[tuple[int, str]] = []
    for ent in entities:
        etype = getattr(ent, "type", None)
        etype = getattr(etype, "value", etype)
        if etype == "text_link" and getattr(ent, "url", None):
            found.append((ent.offset, ent.url))
        elif etype == "url":
            found.append((ent.offset, _strip_trailing(_utf16_slice(text, ent.offset, ent.length))))
    if not found:
        found = [(i, u) for i, u in enumerate(extract_urls_from_text(text))]

    found.sort(key=lambda x: x[0])
    result: List[str] = []
    seen: set[str] = set()
    for _, url in found:
        if not url.lower().startswith(("http://", "https://")):
            url = "https://" + url
        key = normalize_url(url)
        if key and key not in seen:
            seen.add(key)
            result.append(url)
    return result


_IG_POST_RE = re.compile(r"^/(?:[A-Za-z0-9_.]+/)?(?:p|reels?|tv)/([A-Za-z0-9_-]+)")


def normalize_url(url: Optional[str]) -> Optional[str]:
    """Stable key for duplicate detection: no scheme/www/fragment/tracking params/trailing slash."""
    if not url:
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if not host:
        return None
    if host.startswith("www."):
        host = host[4:]
    if host == "m.youtube.com":
        host = "youtube.com"
    path = parts.path or ""
    if path.endswith(".git"):
        path = path[:-4]
    path = path.rstrip("/")
    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    if host == "instagram.com":
        # /p/X, /reel/X, /reels/X, /tv/X and /<user>/p/X are the same post
        m = _IG_POST_RE.match(path)
        if m:
            path = f"/p/{m.group(1)}"
    if host in ("github.com", "instagram.com", "linkedin.com", "x.com", "twitter.com"):
        path = path.lower() if host == "github.com" else path
        query = []
    q = urlencode(sorted(query))
    return urlunsplit(("", host, path, q, "")).lstrip("/")


def is_noise_url(url: str) -> bool:
    return any(p.search(url) for p in _NOISE_PATTERNS)


def host_of(url: Optional[str]) -> str:
    if not url:
        return ""
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


async def resolve_short_url(url: str, timeout: float = 8.0) -> str:
    """Follow redirects for known shorteners (lnkd.in, t.co, bit.ly...). Returns the final URL or the input."""
    if host_of(url) not in SHORTENER_HOSTS:
        return url
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            final = str(resp.url)
            # LinkedIn interstitial page keeps the target in the HTML
            if host_of(final) == "lnkd.in" or "linkedin.com/safety/go" in final:
                m = re.search(r'href="(https?://(?!lnkd\.in|www\.linkedin\.com)[^"]+)"', resp.text)
                if m:
                    return m.group(1)
            return final
    except Exception as err:
        logger.debug(f"Could not resolve short URL {url}: {err}")
        return url
