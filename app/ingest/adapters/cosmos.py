from __future__ import annotations

import asyncio
import html as html_lib
import io
import json
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from curl_cffi import requests
from loguru import logger
from PIL import Image

from app.config import settings
from app.ingest.base import IngestInput, RawItem, SourceAdapter
from app.ingest.media_utils import ensure_jpeg_thumbnail, probe_video_metadata

COSMOS_DOMAINS = ["cosmos.so", "www.cosmos.so", "cdn.cosmos.so"]

DEFAULT_HEADERS = {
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


class CosmosAdapter(SourceAdapter):
    """
    Dedicated Cosmos (cosmos.so) adapter.
    Extracts high-resolution visual curation elements (images, illustrations, moodboards, videos),
    converting AVIF/WebP CDN images into 100% Telegram-compatible high-quality JPEG photos,
    preserving full creator and curator attribution.
    """

    name = "cosmos"

    async def can_handle(self, input_data: IngestInput) -> bool:
        if not input_data.url:
            return False
        url_lower = input_data.url.lower()
        return any(domain in url_lower for domain in COSMOS_DOMAINS)

    def _clean_text(self, text: Optional[str]) -> str:
        if not text:
            return ""
        # Remove custom tags like <n>...</n> and standard HTML tags
        cleaned = html_lib.unescape(text)
        cleaned = re.sub(r"<[^>]+>", "", cleaned)
        return " ".join(cleaned.split()).strip()

    def _fetch_html(self, url: str) -> str:
        """Fetches HTML using curl_cffi with chrome124 impersonation."""
        try:
            resp = requests.get(url, impersonate="chrome124", headers=DEFAULT_HEADERS, timeout=20)
            if resp.status_code == 200:
                return resp.text
        except Exception as e:
            logger.debug(f"curl_cffi chrome124 request failed for {url}: {e}, falling back...")

        resp = requests.get(url, impersonate="chrome", headers=DEFAULT_HEADERS, timeout=20)
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} при обращении к {url}")
        return resp.text

    def _extract_element_data(self, html: str, url: str) -> Dict[str, Any]:
        """Extracts JSON-LD and OpenGraph metadata from a Cosmos element page."""
        element_id = ""
        m_id = re.search(r"/e/(\d+)", url)
        if m_id:
            element_id = m_id.group(1)

        media_ld: Optional[Dict[str, Any]] = None
        for m in re.finditer(r'<script\s+type=[\"\']application/ld\+json[\"\'][^>]*>(.*?)</script>', html, re.DOTALL):
            try:
                data = json.loads(m.group(1))
                blocks = data if isinstance(data, list) else [data]
                for b in blocks:
                    if b.get("@type") in ("ImageObject", "VideoObject", "MediaObject") or "contentUrl" in b:
                        media_ld = b
                        break
                if media_ld:
                    break
            except Exception:
                pass

        # Meta tags fallback
        og_image = re.search(r'<meta\s+property=[\"\']og:image[\"\']\s+content=[\"\'](.*?)[\"\']', html, re.I)
        og_video = re.search(r'<meta\s+property=[\"\']og:video[\"\']\s+content=[\"\'](.*?)[\"\']', html, re.I)
        og_title = re.search(r'<meta\s+property=[\"\']og:title[\"\']\s+content=[\"\'](.*?)[\"\']', html, re.I)
        og_desc = re.search(r'<meta\s+property=[\"\']og:description[\"\']\s+content=[\"\'](.*?)[\"\']', html, re.I)

        content_url = ""
        thumbnail_url = ""
        media_type = "photo"
        title = ""
        desc = ""
        creator_name: Optional[str] = None
        curator_name: Optional[str] = None
        same_as: Optional[str] = None
        width: Optional[int] = None
        height: Optional[int] = None

        if media_ld:
            content_url = media_ld.get("contentUrl") or ""
            thumbnail_url = media_ld.get("thumbnailUrl") or ""
            if media_ld.get("@type") == "VideoObject" or (content_url and content_url.lower().endswith(".mp4")):
                media_type = "video"
            title = media_ld.get("name") or ""
            desc = self._clean_text(media_ld.get("description"))

            creator = media_ld.get("creator")
            if isinstance(creator, dict) and creator.get("name"):
                creator_name = self._clean_text(creator["name"])
            elif isinstance(creator, str):
                creator_name = self._clean_text(creator)

            author = media_ld.get("author")
            if isinstance(author, dict) and author.get("name"):
                curator_name = self._clean_text(author["name"])
            elif isinstance(author, str):
                curator_name = self._clean_text(author)

            same_as = media_ld.get("sameAs")
            width = media_ld.get("width")
            height = media_ld.get("height")

        # Fill fallbacks from Open Graph
        if not content_url:
            if og_video:
                content_url = og_video.group(1)
                media_type = "video"
            elif og_image:
                content_url = og_image.group(1)

        if not title:
            raw_title = og_title.group(1) if og_title else ""
            if raw_title and raw_title.lower() != "found on cosmos":
                title = self._clean_text(raw_title)
            elif element_id:
                title = f"Element #{element_id}"
            else:
                title = "Cosmos Element"

        if not desc and og_desc:
            desc = self._clean_text(og_desc.group(1))

        # Attribution priority: creator (original author) -> curator (saved by on Cosmos)
        primary_author = creator_name or curator_name or "Cosmos"

        return {
            "element_id": element_id,
            "content_url": content_url,
            "thumbnail_url": thumbnail_url,
            "media_type": media_type,
            "title": title,
            "description": desc,
            "creator": creator_name,
            "curator": curator_name,
            "author": primary_author,
            "same_as": same_as,
            "width": width,
            "height": height,
        }

    async def _download_asset(
        self,
        media_url: str,
        media_type: str,
        temp_dir: Path,
        item_prefix: str = "cosmos",
    ) -> Tuple[Path, str, str, Optional[Path]]:
        """
        Downloads the media file from Cosmos CDN.
        Converts AVIF/WebP images to JPEG for Telegram and standard viewer compatibility.
        """
        def _get():
            headers = dict(DEFAULT_HEADERS)
            # If from cdn.cosmos.so and it's an image, prefer JPEG format param
            req_url = media_url
            if media_type == "photo" and "cdn.cosmos.so" in req_url and "format=" not in req_url:
                separator = "&" if "?" in req_url else "?"
                req_url = f"{req_url}{separator}format=jpeg"
            return requests.get(req_url, impersonate="chrome124", headers=headers, timeout=35)

        resp = await asyncio.to_thread(_get)
        if resp.status_code != 200 or len(resp.content) < 100:
            raise RuntimeError(f"HTTP {resp.status_code} при скачивании медиафайла с {media_url}")

        content_bytes = resp.content
        mime_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()

        if media_type == "video" or mime_type.startswith("video/") or media_url.lower().endswith(".mp4"):
            ext = ".mp4"
            mime = "video/mp4"
            target_file = temp_dir / f"{item_prefix}_{uuid.uuid4().hex[:6]}{ext}"
            target_file.write_bytes(content_bytes)

            thumb_path = ensure_jpeg_thumbnail(None, target_file)
            return target_file, mime, "video", thumb_path

        # Process image with PIL
        try:
            im = Image.open(io.BytesIO(content_bytes))
            # Convert AVIF, WebP, or non-JPEG/PNG to high-quality JPEG
            if im.format not in ("JPEG", "PNG"):
                im_rgb = im.convert("RGB") if im.mode in ("RGBA", "P", "LA") else im
                out_buf = io.BytesIO()
                im_rgb.save(out_buf, format="JPEG", quality=95)
                content_bytes = out_buf.getvalue()
                ext = ".jpg"
                mime = "image/jpeg"
            else:
                ext = ".jpg" if im.format == "JPEG" else ".png"
                mime = "image/jpeg" if im.format == "JPEG" else "image/png"
        except Exception as img_err:
            logger.debug(f"Could not inspect image with PIL for {media_url}: {img_err}")
            ext = ".jpg"
            mime = "image/jpeg"

        target_file = temp_dir / f"{item_prefix}_{uuid.uuid4().hex[:6]}{ext}"
        target_file.write_bytes(content_bytes)
        return target_file, mime, "photo", None

    async def fetch(self, input_data: IngestInput) -> List[RawItem]:
        url = input_data.url
        if not url:
            return []

        temp_dir = settings.TEMP_DIR / str(uuid.uuid4())
        temp_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f"Fetching Cosmos resource: {url}")

        # Check if direct CDN link
        parsed = urlparse(url)
        if "cdn.cosmos.so" in parsed.netloc:
            media_path, mime, mtype, thumb = await self._download_asset(url, "photo", temp_dir, "cosmos_cdn")
            return [
                RawItem(
                    filename=media_path.name,
                    mime_type=mime,
                    item_type=mtype,
                    media_path=media_path,
                    thumb_path=thumb,
                    title="Cosmos Media",
                    description="",
                    source_url=url,
                    source_platform="cosmos",
                    file_size=media_path.stat().st_size,
                    metadata={"platform": "cosmos", "original_url": url},
                )
            ]

        # Fetch HTML
        html_text = await asyncio.to_thread(self._fetch_html, url)

        # 1. Single Element Page (/e/<id>)
        if "/e/" in url:
            data = self._extract_element_data(html_text, url)
            if not data.get("content_url"):
                raise RuntimeError("На странице Cosmos не найден адрес медиафайла.")

            media_path, mime, mtype, thumb = await self._download_asset(
                data["content_url"],
                data["media_type"],
                temp_dir,
                f"cosmos_{data['element_id'] or 'elem'}",
            )

            raw_item = RawItem(
                filename=media_path.name,
                mime_type=mime,
                item_type=mtype,
                media_path=media_path,
                thumb_path=thumb,
                title=data["title"],
                description=data["description"],
                source_url=url,
                source_platform="cosmos",
                file_size=media_path.stat().st_size,
                metadata={
                    "platform": "cosmos",
                    "element_id": data["element_id"],
                    "author": data["author"],
                    "creator": data["creator"],
                    "curator": data["curator"],
                    "source_link": data["same_as"],
                    "width": data["width"],
                    "height": data["height"],
                    "original_media_url": data["content_url"],
                },
            )
            return [raw_item]

        # 2. Cluster / Profile / Explore page: find element links
        element_ids = re.findall(r"/e/(\d+)", html_text)
        unique_ids = []
        for eid in element_ids:
            if eid not in unique_ids:
                unique_ids.append(eid)

        if not unique_ids:
            # Fallback: check if the page itself has OpenGraph media
            data = self._extract_element_data(html_text, url)
            if data.get("content_url"):
                media_path, mime, mtype, thumb = await self._download_asset(
                    data["content_url"],
                    data["media_type"],
                    temp_dir,
                    "cosmos_page",
                )
                return [
                    RawItem(
                        filename=media_path.name,
                        mime_type=mime,
                        item_type=mtype,
                        media_path=media_path,
                        thumb_path=thumb,
                        title=data["title"],
                        description=data["description"],
                        source_url=url,
                        source_platform="cosmos",
                        file_size=media_path.stat().st_size,
                        metadata={"platform": "cosmos", "author": data["author"]},
                    )
                ]
            raise RuntimeError(f"На странице Cosmos ({url}) не найдено медиаэлементов.")

        # Extract up to 5 elements from the cluster / profile
        raw_items: List[RawItem] = []
        for eid in unique_ids[:5]:
            elem_url = f"https://www.cosmos.so/e/{eid}"
            try:
                elem_html = await asyncio.to_thread(self._fetch_html, elem_url)
                edata = self._extract_element_data(elem_html, elem_url)
                if not edata.get("content_url"):
                    continue

                media_path, mime, mtype, thumb = await self._download_asset(
                    edata["content_url"],
                    edata["media_type"],
                    temp_dir,
                    f"cosmos_{eid}",
                )

                item = RawItem(
                    filename=media_path.name,
                    mime_type=mime,
                    item_type=mtype,
                    media_path=media_path,
                    thumb_path=thumb,
                    title=edata["title"],
                    description=edata["description"],
                    source_url=elem_url,
                    source_platform="cosmos",
                    file_size=media_path.stat().st_size,
                    metadata={
                        "platform": "cosmos",
                        "element_id": eid,
                        "author": edata["author"],
                        "creator": edata["creator"],
                        "curator": edata["curator"],
                        "source_link": edata["same_as"],
                        "width": edata["width"],
                        "height": edata["height"],
                    },
                )
                raw_items.append(item)
            except Exception as e:
                logger.warning(f"Could not fetch Cosmos element {eid}: {e}")

        if not raw_items:
            raise RuntimeError(f"Не удалось выгрузить элементы из коллекции Cosmos {url}")

        return raw_items
