from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
import httpx
from bs4 import BeautifulSoup
from loguru import logger


HASHTAG_RE = re.compile(r"#([A-Za-zА-Яа-яЁё0-9_-]{2,40})")
URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
GITHUB_REPO_RE = re.compile(r"^/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/.*)?$")

SKIP_OG_DOMAINS = {
    "instagram.com",
    "www.instagram.com",
    "twitter.com",
    "x.com",
    "tiktok.com",
    "www.tiktok.com",
}


def extract_user_hashtags(text: Optional[str]) -> List[str]:
    """Extract unique lowercase hashtags (without '#') from a user message."""
    if not text:
        return []
    seen: List[str] = []
    for match in HASHTAG_RE.findall(text):
        tag = match.strip().lower()
        if tag and tag not in seen:
            seen.append(tag)
    return seen


def extract_user_note(text: Optional[str]) -> str:
    """Return user's comment text with URLs and hashtags stripped."""
    if not text:
        return ""
    cleaned = URL_RE.sub("", text)
    cleaned = HASHTAG_RE.sub("", cleaned)
    return " ".join(cleaned.split()).strip()


async def fetch_github_repo_metadata(url: str, timeout: float = 10.0) -> Optional[Dict[str, Any]]:
    """Fetch public GitHub repository metadata via GitHub REST API."""
    parsed = urlparse(url)
    if parsed.netloc.lower() not in ("github.com", "www.github.com"):
        return None
    m = GITHUB_REPO_RE.match(parsed.path)
    if not m:
        return None
    owner, repo = m.group(1), m.group(2)
    if owner.lower() in {"settings", "explore", "topics", "marketplace", "orgs", "notifications"}:
        return None

    api_url = f"https://api.github.com/repos/{owner}/{repo}"
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(
                api_url,
                headers={
                    "Accept": "application/vnd.github+json",
                    "User-Agent": "save-bot-library/1.0",
                },
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            return {
                "kind": "github_repo",
                "full_name": data.get("full_name"),
                "description": data.get("description"),
                "language": data.get("language"),
                "stars": data.get("stargazers_count"),
                "topics": data.get("topics") or [],
                "homepage": data.get("homepage"),
            }
    except Exception as err:
        logger.debug(f"GitHub API lookup failed for {url}: {err}")
        return None


async def fetch_og_metadata(url: str, timeout: float = 10.0) -> Dict[str, Any]:
    """Fetch Open Graph & standard HTML meta tags from a URL."""
    parsed = urlparse(url)
    if parsed.netloc.lower() in SKIP_OG_DOMAINS:
        return {}

    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
                    "Accept": "text/html,application/xhtml+xml",
                },
            )
            if resp.status_code >= 400:
                return {}
            content_type = resp.headers.get("content-type", "")
            if "html" not in content_type.lower():
                return {}

            soup = BeautifulSoup(resp.text[:200_000], "html.parser")

            def _meta(prop: str, attr: str = "property") -> Optional[str]:
                tag = soup.find("meta", attrs={attr: prop})
                if tag and tag.get("content"):
                    return str(tag["content"]).strip()
                return None

            og_title = _meta("og:title") or _meta("twitter:title", "name")
            if not og_title and soup.title and soup.title.string:
                og_title = soup.title.string.strip()

            og_desc = (
                _meta("og:description")
                or _meta("description", "name")
                or _meta("twitter:description", "name")
            )
            og_site = _meta("og:site_name")
            og_image = _meta("og:image") or _meta("twitter:image", "name") or _meta("twitter:image:src", "name")
            if og_image and og_image.startswith("//"):
                og_image = "https:" + og_image
            elif og_image and og_image.startswith("/"):
                og_image = f"{parsed.scheme}://{parsed.netloc}{og_image}"

            result: Dict[str, Any] = {}
            if og_title:
                result["og_title"] = og_title[:300]
            if og_desc:
                result["og_description"] = og_desc[:600]
            if og_site:
                result["og_site_name"] = og_site[:120]
            if og_image and og_image.startswith("http"):
                result["og_image"] = og_image[:1000]
            return result
    except Exception as err:
        logger.debug(f"OG fetch failed for {url}: {err}")
        return {}


async def fetch_url_metadata(url: Optional[str]) -> Dict[str, Any]:
    """Fetch combined GitHub API or Open Graph metadata for a URL."""
    if not url:
        return {}
    gh = await fetch_github_repo_metadata(url)
    if gh:
        meta: Dict[str, Any] = {"github": gh}
        # GitHub social preview card is a good thumbnail for the repo card
        og = await fetch_og_metadata(url)
        if og:
            meta["og"] = og
        return meta
    og = await fetch_og_metadata(url)
    return {"og": og} if og else {}
