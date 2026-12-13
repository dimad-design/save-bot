from __future__ import annotations

import asyncio
import html as html_lib
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse, urljoin
from PIL import Image
from curl_cffi import requests
from loguru import logger

from app.config import settings
from app.ingest.base import IngestInput, RawItem, SourceAdapter

# Patterns to ignore (logos, tracking pixels, blur placeholders, header decorations)
IGNORE_PATTERNS = [
    "favicon",
    "avatar",
    "logo",
    "icon",
    "pixel",
    "track",
    "spinner",
    "loader",
    "badge",
    "blur",
    "10x10",
    "1x1",
    "375x",
    "768x",
    "bubble-trail",
    "brand-bubble",
    "header-bg",
    "hero-bg",
    "footer",
    "resize:fill",
    ":fill:",
    "/resize:",
    "gravatar",
    "profile",
    "author",
    "/user/",
    "_crop",
    "emoji",
]

# Project container markers to isolate actual case study content
CONTAINER_MARKERS = [
    'class="project__content',
    "class='project__content",
    'class="project__wrapper',
    "class='project__wrapper",
    'class="project__main',
    "class='project__main",
    'class="case__content',
    'class="case-content',
    'class="project-content',
    '<article',
    '<main',
    'class="t-project',
    'class="project',
    'class="case',
]


class GenericWebAdapter(SourceAdapter):
    """
    Universal Web & Portfolio Adapter.
    Extracts case studies, portfolio projects, articles, and general web media
    (e.g., Studio Dumbar, Behance, design studios, blogs, landing pages).
    Accurately scopes to the project content container to avoid generic site headers.
    """

    name = "generic_web"

    async def can_handle(self, input_data: IngestInput) -> bool:
        if not input_data.url:
            return False
        url_lower = input_data.url.lower()
        if not (url_lower.startswith("http://") or url_lower.startswith("https://")):
            return False
        if any(h in url_lower for h in ["localhost", "127.0.0.1", "0.0.0.0"]):
            return False
        return True

    def _clean_text(self, text: Optional[str]) -> str:
        if not text:
            return ""
        cleaned = html_lib.unescape(text)
        cleaned = re.sub(r"<[^>]+>", "", cleaned)
        return " ".join(cleaned.split()).strip()

    def _extract_metadata(self, html: str, url: str) -> Dict[str, str]:
        """Extracts title, project intro/description, author/site name, and domain."""
        domain = urlparse(url).netloc.lower().replace("www.", "")

        # 1. Title candidates
        og_title = re.search(r'<meta\s+property=[\"\']og:title[\"\']\s+content=[\"\'](.*?)[\"\']', html, re.I)
        tw_title = re.search(r'<meta\s+name=[\"\']twitter:title[\"\']\s+content=[\"\'](.*?)[\"\']', html, re.I)
        h1_match = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.I | re.S)
        title_match = re.search(r'<title[^>]*>(.*?)</title>', html, re.I | re.S)

        t_og = self._clean_text(og_title.group(1)) if og_title else ""
        t_tw = self._clean_text(tw_title.group(1)) if tw_title else ""
        t_h1 = self._clean_text(h1_match.group(1)) if h1_match else ""
        t_page = self._clean_text(title_match.group(1)) if title_match else ""

        # Prioritize full descriptive title (e.g. detailed h1 over short og:title)
        if t_h1 and len(t_h1) > len(t_og) and (not t_og or t_og.lower() in t_h1.lower()):
            title = t_h1
        else:
            title = t_og or t_tw or t_h1 or t_page or domain

        # 2. Description: prioritize specific project intro over generic site slogan
        intro_patterns = [
            r'class=[\"\'][^\"\']*(?:project__intro|case__intro|article__intro|entry-content|project-description|project-summary|case-summary)[^\"\']*[\"\'][^>]*>(.*?)</div>',
            r'<article[^>]*>.*?<p[^>]*>(.*?)</p>',
            r'<main[^>]*>.*?<p[^>]*>(.*?)</p>',
        ]

        desc = ""
        for pat in intro_patterns:
            m = re.search(pat, html, re.I | re.S)
            if m:
                t = self._clean_text(m.group(1))
                if len(t) >= 40:
                    desc = t
                    break

        if not desc:
            og_desc = re.search(
                r'<meta\s+(?:property=[\"\']og:description[\"\']|name=[\"\'](?:description|twitter:description)[\"\'])\s+content=[\"\'](.*?)[\"\']',
                html,
                re.I,
            )
            desc = self._clean_text(og_desc.group(1)) if og_desc else ""

        if not desc:
            p_match = re.search(r'<p[^>]*>(.*?)</p>', html, re.I | re.S)
            if p_match:
                desc = self._clean_text(p_match.group(1))

        # 3. Author / Site name
        og_site = re.search(r'<meta\s+property=[\"\']og:site_name[\"\']\s+content=[\"\'](.*?)[\"\']', html, re.I)
        meta_author = re.search(r'<meta\s+name=[\"\']author[\"\']\s+content=[\"\'](.*?)[\"\']', html, re.I)

        author = self._clean_text(og_site.group(1)) if og_site else ""
        if not author and meta_author:
            author = self._clean_text(meta_author.group(1))
        if not author and " - " in t_page:
            author = t_page.split(" - ")[0].strip()
        elif not author and " | " in t_page:
            author = t_page.split(" | ")[-1].strip()

        if not author:
            author = domain

        return {
            "title": title,
            "description": desc,
            "author": author,
            "domain": domain,
        }

    def _extract_project_media(self, html: str, base_url: str) -> List[Tuple[str, str]]:
        """
        Extracts candidate media items (type, url) scoped to the project container,
        preserving DOM order and deduplicating resolution variants.
        """
        # Scope to project container if possible
        scoped_html = html
        for marker in CONTAINER_MARKERS:
            idx = scoped_html.find(marker)
            if idx != -1:
                scoped_html = scoped_html[idx:]
                break

        clean_html = html_lib.unescape(scoped_html).replace("\\/", "/")

        def get_stem(u: str) -> str:
            name = u.split("/")[-1].split("?")[0]
            return re.sub(r"-(?:\d+x\d*|\d*x\d+|\d+w|blur\d*)\b", "", name).lower()

        candidates: List[Tuple[str, str]] = []
        seen_stems = set()

        for m in re.finditer(r'(https?://[^\s\"\'<>]+\.(?:mp4|png|jpg|jpeg|webp)(?:\?[^\s\"\'<>]*)?)', clean_html):
            u = m.group(1)
            u_clean = u.split("?")[0]
            if any(ign in u_clean.lower() for ign in IGNORE_PATTERNS):
                continue

            stem = get_stem(u_clean)
            if stem not in seen_stems:
                seen_stems.add(stem)
                mtype = "video" if u_clean.lower().endswith(".mp4") else "photo"
                candidates.append((mtype, u))

        # If scoped container yielded no media, fallback to whole page (still ignoring IGNORE_PATTERNS)
        if not candidates:
            whole_clean = html_lib.unescape(html).replace("\\/", "/")
            for m in re.finditer(r'(https?://[^\s\"\'<>]+\.(?:mp4|png|jpg|jpeg|webp)(?:\?[^\s\"\'<>]*)?)', whole_clean):
                u = m.group(1)
                u_clean = u.split("?")[0]
                if any(ign in u_clean.lower() for ign in IGNORE_PATTERNS):
                    continue
                stem = get_stem(u_clean)
                if stem not in seen_stems:
                    seen_stems.add(stem)
                    mtype = "video" if u_clean.lower().endswith(".mp4") else "photo"
                    candidates.append((mtype, u))

        return candidates

    async def fetch(self, input_data: IngestInput) -> List[RawItem]:
        url = input_data.url
        if not url:
            return []

        temp_dir = settings.TEMP_DIR / str(uuid.uuid4())
        temp_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f"Fetching generic webpage: {url}")

        def _get_page():
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9,ru;q=0.8",
                "Sec-Ch-Ua": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
                "Sec-Ch-Ua-Mobile": "?0",
                "Sec-Ch-Ua-Platform": '"macOS"',
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "none",
                "Sec-Fetch-User": "?1",
                "Upgrade-Insecure-Requests": "1",
            }
            try:
                return requests.get(url, impersonate="chrome124", headers=headers, timeout=25)
            except Exception:
                return requests.get(url, impersonate="chrome", headers=headers, timeout=25)

        try:
            resp = await asyncio.to_thread(_get_page)
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code} при запросе страницы {url}")
            html_text = resp.text
        except Exception as e:
            logger.error(f"Failed to fetch webpage {url}: {e}")
            raise RuntimeError(f"Не удалось загрузить страницу по ссылке: {e}") from e

        meta = self._extract_metadata(html_text, url)
        media_candidates = self._extract_project_media(html_text, url)

        if not media_candidates:
            raise RuntimeError(
                f"На странице {meta['domain']} не найдено медиафайлов проекта."
            )

        logger.info(f"Found {len(media_candidates)} project media candidate(s) for '{meta['title']}'")

        raw_items: List[RawItem] = []
        total_downloaded_bytes = 0
        max_items = 5  # Capture up to 5 key showcase items from the project

        for mtype, murl in media_candidates[:10]:
            if len(raw_items) >= max_items:
                break

            try:
                logger.info(f"Downloading project asset ({mtype}): {murl}")
                asset_resp = await asyncio.to_thread(
                    lambda u=murl: requests.get(u, impersonate="chrome", timeout=35)
                )
                if asset_resp.status_code != 200 or len(asset_resp.content) < 2048:
                    continue

                content_len = len(asset_resp.content)
                size_mb = content_len / (1024 * 1024)
                if size_mb > settings.MAX_FILE_SIZE_MB:
                    continue

                # Extension & MIME
                clean_path = murl.split("?")[0].lower()
                if clean_path.endswith(".mp4"):
                    ext, mime, item_t = ".mp4", "video/mp4", "video"
                elif clean_path.endswith(".png"):
                    ext, mime, item_t = ".png", "image/png", "photo"
                elif clean_path.endswith(".webp"):
                    ext, mime, item_t = ".webp", "image/webp", "photo"
                else:
                    ext, mime, item_t = ".jpg", "image/jpeg", "photo"

                filename = f"proj_{len(raw_items) + 1}_{uuid.uuid4().hex[:6]}{ext}"
                target_file = temp_dir / filename
                target_file.write_bytes(asset_resp.content)

                if item_t == "photo":
                    try:
                        with Image.open(target_file) as im:
                            w, h = im.size
                            if w < 250 or h < 200:
                                logger.info(f"Skipping small thumbnail/avatar {murl} ({w}x{h})")
                                target_file.unlink(missing_ok=True)
                                continue
                    except Exception as img_err:
                        logger.debug(f"Could not check image dimensions for {murl}: {img_err}")

                raw_item = RawItem(
                    filename=filename,
                    mime_type=mime,
                    item_type=item_t,
                    media_path=target_file,
                    title=meta["title"],
                    description=meta["description"],
                    source_url=url,
                    source_platform=meta["domain"],
                    file_size=content_len,
                    metadata={
                        "platform": meta["domain"],
                        "author": meta["author"],
                        "original_url": murl,
                    },
                )
                raw_items.append(raw_item)
                total_downloaded_bytes += content_len

                # Total safety limit: 45MB across all items
                if total_downloaded_bytes > 45 * 1024 * 1024:
                    break

            except Exception as dl_err:
                logger.warning(f"Failed to download asset {murl}: {dl_err}")

        if not raw_items:
            raise RuntimeError(
                f"Не удалось успешно скачать медиафайлы проекта с {meta['domain']}."
            )

        return raw_items
