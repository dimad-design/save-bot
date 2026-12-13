"""
One incoming Telegram message -> one Capture -> N resources on shelves.

Rules (keep simple, tune when seen in use):
- Plain link: one resource. Pages are NOT scraped for images; the og:image becomes the card preview.
- Media post (Instagram, TikTok, YouTube, Pinterest, Dribbble, Cosmos, direct file, Telegram photo/video):
  one "media" resource with every file of the post in its gallery.
- Text post (LinkedIn, X) or forwarded Telegram message: the agent extracts the resources it lists.
  If it lists nothing, the post itself is saved (with its media).
- Prompts found in the text become "prompt" resources.
- A URL already in the library is not duplicated: the capture is added to its sources.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import httpx
from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.capture.shelves import guess_shelf, shelf_from_hashtags
from app.capture.urls import (
    extract_message_urls,
    extract_urls_from_text,
    host_of,
    is_noise_url,
    normalize_url,
    resolve_short_url,
)
from app.db.models import Capture, Item, User
from app.db.repository import Repository
from app.enrich.llm import ExtractedResource, extract_resources
from app.enrich.metadata import HASHTAG_RE, extract_user_hashtags, fetch_url_metadata
from app.enrich.service import enrich_item
from app.ingest.base import IngestInput, RawItem
from app.ingest.manager import IngestManager, default_ingest_manager

MEDIA_POST_HOSTS = {
    "instagram.com", "tiktok.com", "vm.tiktok.com", "youtube.com", "youtu.be", "pinterest.com", "pin.it",
    "dribbble.com", "cosmos.so", "vimeo.com",
}
TEXT_POST_HOSTS = {"linkedin.com", "x.com", "twitter.com"}
DIRECT_MEDIA_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".mp4", ".mov", ".webm")
MAX_PREVIEW_BYTES = 5 * 1024 * 1024


def _host_match(host: str, hosts: set[str]) -> bool:
    return any(host == h or host.endswith("." + h) for h in hosts)


def _is_media_post(url: str) -> bool:
    return _host_match(host_of(url), MEDIA_POST_HOSTS) or url.lower().split("?")[0].endswith(DIRECT_MEDIA_EXT)


def _is_text_post(url: str) -> bool:
    host = host_of(url)
    if not _host_match(host, TEXT_POST_HOSTS):
        return False
    low = url.lower()
    return "/posts/" in low or "/feed/update" in low or "/pulse/" in low or "/status/" in low


def _forward_name(message: Any) -> Optional[str]:
    origin = getattr(message, "forward_origin", None)
    if not origin:
        return None
    for attr in ("chat", "sender_chat"):
        chat = getattr(origin, attr, None)
        if chat is not None and getattr(chat, "title", None):
            return chat.title
    user = getattr(origin, "sender_user", None)
    if user is not None:
        return getattr(user, "full_name", None)
    return getattr(origin, "sender_user_name", None)


def _has_media(message: Any) -> bool:
    return any(getattr(message, a, None) for a in ("photo", "video", "document", "animation", "audio", "voice"))


def _tg_file_id(message: Any) -> Optional[str]:
    """Telegram's stable id of the message's file: the same file forwarded again has the same id."""
    photo = getattr(message, "photo", None)
    media = photo[-1] if photo else None
    for attr in ("video", "animation", "document", "audio", "voice"):
        media = media or getattr(message, attr, None)
    uid = getattr(media, "file_unique_id", None)
    return uid if isinstance(uid, str) and uid else None


def _text_without_urls(text: str) -> str:
    stripped = text
    for u in extract_urls_from_text(text):
        stripped = stripped.replace(u, " ")
    stripped = HASHTAG_RE.sub(" ", stripped)
    return " ".join(stripped.split())


@dataclass
class SavedResource:
    item: Item
    is_new: bool
    raws: List[RawItem] = field(default_factory=list)
    restored: bool = False  # was in the archive, sent again -> back in the library


@dataclass
class CaptureOutcome:
    capture: Capture
    saved: List[SavedResource] = field(default_factory=list)
    appended_to_album: bool = False

    @property
    def new_items(self) -> List[Item]:
        return [s.item for s in self.saved if s.is_new]

    @property
    def duplicates(self) -> List[Item]:
        return [s.item for s in self.saved if not s.is_new]

    @property
    def restored(self) -> List[Item]:
        return [s.item for s in self.saved if s.restored]

    @property
    def counts(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for it in self.new_items:
            counts[it.item_type] = counts.get(it.item_type, 0) + 1
        return counts


class CaptureProcessor:
    def __init__(self, session: AsyncSession, user: User, ingest: Optional[IngestManager] = None, event_source: str = "sync"):
        self.session = session
        self.user = user
        self.repo = Repository(session)
        self.ingest = ingest or default_ingest_manager
        self.event_source = event_source

    # ---------- public ----------
    async def process(self, message: Any, bot: Any) -> CaptureOutcome:
        text = getattr(message, "text", None) or getattr(message, "caption", None) or ""
        source_name = _forward_name(message)
        is_forward = source_name is not None or getattr(message, "forward_origin", None) is not None
        user_text = None if is_forward else text
        chat_id = getattr(getattr(message, "chat", None), "id", None)

        media_group_id = getattr(message, "media_group_id", None)
        if media_group_id and _has_media(message):
            outcome = await self._append_to_album(message, bot, media_group_id, chat_id)
            if outcome:
                return outcome

        # 1. Links of the message (visible + hidden text links), shorteners resolved, noise dropped
        urls: List[str] = []
        seen: set[str] = set()
        for raw_url in extract_message_urls(message):
            url = await resolve_short_url(raw_url)
            key = normalize_url(url)
            if key and key not in seen and not is_noise_url(url):
                seen.add(key)
                urls.append(url)

        capture = Capture(
            id=str(uuid.uuid4()),
            user_id=self.user.id,
            text=text or None,
            source_name=source_name,
            chat_id=chat_id,
            message_id=getattr(message, "message_id", None),
            media_group_id=media_group_id,
        )
        self.session.add(capture)
        await self.session.flush()
        outcome = CaptureOutcome(capture=capture)

        # 2. The post itself: Telegram media, or a single media/text post link
        post_raws: List[RawItem] = []
        post_url: Optional[str] = None
        post_is_media_platform = False
        post_text = text
        if _has_media(message):
            capture.platform = "telegram"
            _, post_raws = await self._safe_fetch(IngestInput(url=None, message=message, bot=bot, user_id=self.user.id))
        elif len(urls) == 1 and (_is_media_post(urls[0]) or _is_text_post(urls[0])):
            post_url = urls[0]
            post_is_media_platform = _is_media_post(post_url)
            capture.platform = host_of(post_url)
            _, post_raws = await self._safe_fetch(IngestInput(url=post_url, message=message, bot=bot, user_id=self.user.id))
            desc = next((r.description for r in post_raws if r.description), None)
            if not desc and not post_is_media_platform:
                og = (await fetch_url_metadata(post_url)).get("og") or {}
                desc = og.get("og_description")
            if desc:
                post_text = f"{text}\n\n{desc}".strip()
        elif is_forward:
            capture.platform = "telegram"
        elif urls:
            capture.platform = host_of(urls[0])
        capture.source_url = post_url or (urls[0] if len(urls) == 1 else None)

        # 3. Candidate resource links: message links + links inside the fetched post text
        candidates = [u for u in urls if u != post_url]
        if post_url:
            for inner in extract_urls_from_text(post_text):
                inner = await resolve_short_url(inner)
                key = normalize_url(inner)
                if key and key not in seen and not is_noise_url(inner) and key != normalize_url(post_url):
                    seen.add(key)
                    candidates.append(inner)

        # 4. Ask the agent to split the message when there is more than a bare link
        rest_text = _text_without_urls(post_text)
        needs_agent = len(candidates) > 1 or len(rest_text) > 60 or bool(post_url and candidates)
        extraction = None
        if needs_agent and (candidates or rest_text):
            extraction = await extract_resources(
                text=post_text, urls=candidates, platform=capture.platform, source_name=source_name
            )

        if extraction:
            resources = list(extraction.resources)
            listed = {r.url for r in resources if r.url} | set(extraction.skip_urls)
            resources += [ExtractedResource(url=u) for u in candidates if u not in listed]
            prompts = extraction.prompts
        else:
            resources = [ExtractedResource(url=u) for u in candidates]
            prompts = []

        # 5. Save the post / media itself
        keep_post = bool(post_raws) and (post_is_media_platform or not resources or (capture.platform == "telegram" and len(resources) <= 1 and not prompts))
        attach_preview_to: Optional[ExtractedResource] = None
        if post_raws and capture.platform == "telegram" and len(resources) == 1 and not prompts:
            # Screenshot + one link: the link is the resource, the picture is its preview
            attach_preview_to = resources[0]
            keep_post = False

        if keep_post:
            await self._save_post(
                outcome, post_raws, post_url, post_text, user_text,
                is_media=post_is_media_platform or capture.platform == "telegram",
                tg_file=None if post_url else _tg_file_id(message),
            )
        elif post_url and not resources and not prompts:
            # Text post we could not fetch and nothing extracted: save the link itself
            resources = [ExtractedResource(url=post_url)]

        # 6. Resources and prompts
        for res in resources:
            raws = post_raws if res is attach_preview_to else []
            await self._save_resource(outcome, res, user_text, preview_raws=raws)
        for pr in prompts:
            await self._save_prompt(outcome, pr.title, pr.text, post_url)

        # 7. Text only, nothing recognized: keep it as a prompt / note to review
        if not outcome.saved and not urls and not post_raws and rest_text:
            await self._save_prompt(outcome, rest_text[:80], text, None, needs_review=True)

        capture.kind = self._capture_kind(outcome, post_raws, post_url, urls)
        capture.result = {
            "counts": outcome.counts,
            "item_ids": [s.item.id for s in outcome.saved if s.is_new],
            "duplicate_ids": [s.item.id for s in outcome.saved if not s.is_new],
        }
        await self.session.flush()
        return outcome

    # ---------- steps ----------
    async def _safe_fetch(self, input_data: IngestInput) -> tuple[Optional[str], List[RawItem]]:
        try:
            adapter = await self.ingest.find_adapter(input_data)
            if not adapter or adapter.name == "generic_web":
                return None, []
            logger.info(f"Fetching post via adapter: {adapter.name}")
            return adapter.name, (await adapter.fetch(input_data) or [])
        except Exception as err:
            logger.warning(f"Adapter fetch failed for {input_data.url or 'telegram media'}: {err}")
            return None, []

    async def _find_existing(self, url_key: Optional[str]) -> Optional[Item]:
        if not url_key:
            return None
        stmt = (
            select(Item)
            .where(Item.user_id == self.user.id, Item.url_key == url_key, Item.deleted_at.is_(None))
            .order_by(Item.created_at.asc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def _find_by_tg_file(self, file_id: Optional[str]) -> Optional[Item]:
        """A Telegram file already saved: the first file of a post or any photo of its album."""
        if not file_id:
            return None
        found = await self._find_existing(f"tg:{file_id}")
        if found:
            return found
        stmt = select(Item).where(
            Item.user_id == self.user.id, Item.deleted_at.is_(None), Item.url_key.like("tg:%")
        )
        for item in (await self.session.execute(stmt)).scalars():
            if file_id in ((item.meta_info or {}).get("tg_files") or []):
                return item
        return None

    async def _mark_seen_again(self, outcome: CaptureOutcome, item: Item) -> None:
        restored = item.archived_at is not None
        if restored:
            item.archived_at = None
        meta = dict(item.meta_info or {})
        ids = list(meta.get("capture_ids") or ([item.capture_id] if item.capture_id else []))
        if outcome.capture.id not in ids:
            ids.append(outcome.capture.id)
        meta["capture_ids"] = ids
        item.meta_info = meta
        await self.repo.record_event(
            item_id=item.id, action="updated", source=self.event_source,
            payload={"seen_again": True, "capture_id": outcome.capture.id, "restored": restored},
        )
        outcome.saved.append(SavedResource(item=item, is_new=False, restored=restored))

    def _new_item(self, outcome: CaptureOutcome, **kwargs: Any) -> Item:
        meta = dict(kwargs.pop("meta_info", None) or {})
        meta["capture_ids"] = [outcome.capture.id]
        if outcome.capture.source_name:
            meta.setdefault("forwarded_from", outcome.capture.source_name)
        item = Item(
            id=str(uuid.uuid4()),
            user_id=self.user.id,
            capture_id=outcome.capture.id,
            meta_info=meta,
            status="stored",
            **kwargs,
        )
        self.session.add(item)
        return item

    async def _record_added(self, item: Item) -> None:
        await self.repo.record_event(
            item_id=item.id, action="added", source=self.event_source,
            payload={
                "title": item.title, "source_url": item.source_url, "source_platform": item.source_platform,
                "item_type": item.item_type, "capture_id": item.capture_id,
                "tags": item.tags_text.split() if item.tags_text else [],
            },
        )

    async def _attach_files(self, item: Item, raws: List[RawItem]) -> None:
        stored = await self.ingest.store_media(raws, user_id=self.user.id, item_id=item.id)
        if not stored:
            return
        primary = stored[0]
        item.storage_key = primary["key"]
        item.thumb_key = primary["thumb_key"] or item.thumb_key
        item.mime_type = primary["mime"] or item.mime_type
        item.file_size = sum(int(s.get("size") or 0) for s in stored)
        meta = dict(item.meta_info or {})
        meta["media_kind"] = primary["kind"]
        for k in ("width", "height", "duration"):
            if primary.get(k):
                meta[k] = primary[k]
        if len(stored) > 1:
            meta["gallery"] = stored
        item.meta_info = meta

    async def _save_post(
        self, outcome: CaptureOutcome, raws: List[RawItem], post_url: Optional[str], post_text: str,
        user_text: Optional[str], is_media: bool, tg_file: Optional[str] = None,
    ) -> None:
        url_key = normalize_url(post_url) or (f"tg:{tg_file}" if tg_file else None)
        existing = await self._find_existing(url_key) or await self._find_by_tg_file(tg_file)
        if existing:
            await self._mark_seen_again(outcome, existing)
            return
        first = raws[0]
        meta = dict(first.metadata or {})
        if tg_file:
            meta["tg_files"] = [tg_file]
        item = self._new_item(
            outcome,
            title=first.title,
            description=(first.description or post_text or None),
            item_type="media" if is_media else "read",
            source_url=post_url,
            source_platform=first.source_platform,
            url_key=url_key,
            meta_info=meta,
        )
        await self.session.flush()
        await self._attach_files(item, raws)
        await self._enrich(item, user_text, extra_meta={}, hint=item.item_type)
        await self._record_added(item)
        outcome.saved.append(SavedResource(item=item, is_new=True, raws=raws))

    async def _save_resource(
        self, outcome: CaptureOutcome, res: ExtractedResource, user_text: Optional[str], preview_raws: List[RawItem],
    ) -> None:
        url_key = normalize_url(res.url)
        existing = await self._find_existing(url_key)
        if existing:
            await self._mark_seen_again(outcome, existing)
            return

        if not res.url:
            item = self._new_item(
                outcome, title=res.name, summary=res.summary, item_type=res.shelf or "resource",
                source_platform="text", needs_review=True,
            )
            await self.session.flush()
            await self._record_added(item)
            outcome.saved.append(SavedResource(item=item, is_new=True))
            return

        meta = await fetch_url_metadata(res.url)
        item = self._new_item(
            outcome,
            title=res.name,
            summary=res.summary,
            item_type=res.shelf or guess_shelf(res.url, meta),
            source_url=res.url,
            source_platform=host_of(res.url) or "web",
            url_key=url_key,
        )
        await self.session.flush()
        if preview_raws:
            await self._attach_files(item, preview_raws)
        else:
            await self._attach_preview_image(item, ((meta.get("og") or {}).get("og_image")))
        await self._enrich(item, user_text, extra_meta=meta, hint=res.shelf)
        await self._record_added(item)
        outcome.saved.append(SavedResource(item=item, is_new=True, raws=preview_raws))

    async def _save_prompt(
        self, outcome: CaptureOutcome, title: str, text: str, source_url: Optional[str], needs_review: bool = False,
    ) -> None:
        item = self._new_item(
            outcome, title=title, description=text, item_type="prompt",
            source_url=source_url, source_platform="text", needs_review=needs_review,
        )
        await self.session.flush()
        await self._record_added(item)
        outcome.saved.append(SavedResource(item=item, is_new=True))

    async def _attach_preview_image(self, item: Item, image_url: Optional[str]) -> None:
        if not image_url:
            return
        try:
            async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
                resp = await client.get(image_url, headers={"User-Agent": "Mozilla/5.0"})
            ctype = resp.headers.get("content-type", "")
            if resp.status_code != 200 or not ctype.startswith("image/") or len(resp.content) > MAX_PREVIEW_BYTES:
                return
            ext = {"image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}.get(ctype.split(";")[0], ".jpg")
            item.thumb_key = await self.ingest.storage.save(
                user_id=self.user.id, item_id=item.id, filename=f"preview{ext}", data=resp.content
            )
        except Exception as err:
            logger.debug(f"Preview image download failed for {image_url}: {err}")

    async def _enrich(self, item: Item, user_text: Optional[str], extra_meta: Dict[str, Any], hint: Optional[str]) -> None:
        try:
            await enrich_item(
                session=self.session, item=item, user_text=user_text,
                event_source=self.event_source, extra_meta=extra_meta, shelf_hint=hint,
            )
        except Exception as err:
            logger.warning(f"Enrichment failed for item {item.id}: {err}")
            forced = shelf_from_hashtags(extract_user_hashtags(user_text))
            if forced:
                item.item_type = forced

    async def _append_to_album(self, message: Any, bot: Any, media_group_id: str, chat_id: Optional[int]) -> Optional[CaptureOutcome]:
        stmt = (
            select(Capture)
            .where(Capture.user_id == self.user.id, Capture.media_group_id == media_group_id, Capture.chat_id == chat_id)
            .limit(1)
        )
        capture = (await self.session.execute(stmt)).scalar_one_or_none()
        if not capture:
            return None
        item_ids = (capture.result or {}).get("item_ids") or []
        item = None
        for iid in item_ids:
            candidate = await self.session.get(Item, iid)
            if candidate is not None and candidate.storage_key:
                item = candidate
                break
        outcome = CaptureOutcome(capture=capture, appended_to_album=True)
        if item is None:
            return outcome
        _, raws = await self._safe_fetch(IngestInput(url=None, message=message, bot=bot, user_id=self.user.id))
        stored = await self.ingest.store_media(raws, user_id=self.user.id, item_id=item.id)
        if stored:
            meta = dict(item.meta_info or {})
            gallery = list(meta.get("gallery") or [{
                "key": item.storage_key, "thumb_key": item.thumb_key, "kind": meta.get("media_kind"),
                "mime": item.mime_type, "size": item.file_size,
            }])
            gallery.extend(stored)
            meta["gallery"] = gallery
            file_id = _tg_file_id(message)
            if file_id and item.url_key and item.url_key.startswith("tg:"):
                meta["tg_files"] = list(meta.get("tg_files") or []) + [file_id]
            item.meta_info = meta
            item.file_size = (item.file_size or 0) + sum(int(s.get("size") or 0) for s in stored)
            await self.session.flush()
        for r in raws:
            r.cleanup()
        return outcome

    @staticmethod
    def _capture_kind(outcome: CaptureOutcome, post_raws: List[RawItem], post_url: Optional[str], urls: List[str]) -> str:
        if len(outcome.saved) > 1:
            return "collection"
        if post_raws and not post_url:
            return "media"
        if post_url:
            return "post"
        if urls:
            return "link"
        return "text"


async def process_capture(message: Any, bot: Any, session: AsyncSession, user: User, event_source: str = "sync",
                          ingest: Optional[IngestManager] = None) -> CaptureOutcome:
    return await CaptureProcessor(session, user, ingest=ingest, event_source=event_source).process(message, bot)
