from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, List, Optional

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.capture.processor as processor_mod
from app.capture.processor import process_capture
from app.capture.shelves import format_counts, guess_shelf, shelf_from_hashtags
from app.capture.urls import extract_message_urls, is_noise_url, normalize_url
from app.db.base import Base
from app.db.models import Capture, Event, Item, User
from app.enrich.llm import ExtractedPrompt, ExtractedResource, ExtractionResult
from app.ingest.base import RawItem


# ---------- pure helpers ----------

def test_normalize_url_merges_variants():
    a = normalize_url("https://www.github.com/Owner/Repo/?utm_source=tg")
    b = normalize_url("http://github.com/owner/repo.git")
    assert a == b == "github.com/owner/repo"
    assert normalize_url("https://example.com/page?b=2&a=1#x") == normalize_url("https://example.com/page/?a=1&b=2")
    assert normalize_url("https://example.com/p?id=1") != normalize_url("https://example.com/p?id=2")


def test_normalize_url_instagram_post_variants_are_one_key():
    key = normalize_url("https://www.instagram.com/p/ABC_1-x/?igsh=xyz")
    assert key == "instagram.com/p/ABC_1-x"
    for v in ("https://instagram.com/reel/ABC_1-x/", "https://instagram.com/reels/ABC_1-x",
              "https://www.instagram.com/tv/ABC_1-x/", "https://instagram.com/some.user/p/ABC_1-x/"):
        assert normalize_url(v) == key
    assert normalize_url("https://instagram.com/reel/OTHER/") != key


def test_noise_urls():
    assert is_noise_url("https://t.me/somechannel")
    assert is_noise_url("https://www.linkedin.com/in/someone/")
    assert not is_noise_url("https://t.me/somechannel/123")
    assert not is_noise_url("https://github.com/a/b")


def test_extract_message_urls_includes_hidden_text_links():
    text = "Подборка: Cursor и репо https://github.com/a/b."
    msg = SimpleNamespace(
        text=text,
        entities=[
            SimpleNamespace(type="text_link", offset=10, length=6, url="https://cursor.com"),
            SimpleNamespace(type="url", offset=text.index("https"), length=len("https://github.com/a/b."), url=None),
        ],
    )
    assert extract_message_urls(msg) == ["https://cursor.com", "https://github.com/a/b"]


def test_guess_shelf_specific_beats_generic():
    gh_skill = {"github": {"full_name": "x/pdf-skill", "description": "Claude Code skill for PDFs", "topics": []}}
    gh_ui = {"github": {"full_name": "x/ui", "description": "Beautiful React components", "topics": ["shadcn"]}}
    gh_plain = {"github": {"full_name": "x/db", "description": "A database", "topics": []}}
    assert guess_shelf("https://github.com/x/pdf-skill", gh_skill) == "skill"
    assert guess_shelf("https://github.com/x/ui", gh_ui) == "component"
    assert guess_shelf("https://github.com/x/db", gh_plain) == "repo"
    assert guess_shelf("https://21st.dev/some/button") == "component"
    assert guess_shelf("https://www.instagram.com/p/abc/") == "media"
    assert guess_shelf("https://medium.com/@x/post") == "read"
    assert guess_shelf("https://linear.app") == "resource"
    assert shelf_from_hashtags(["motion", "референс"]) == "media"


def test_format_counts():
    assert format_counts({"repo": 3, "resource": 2, "prompt": 1}) == "3 репо · 1 промпт · 2 ресурса"
    assert format_counts({"skill": 5}) == "5 скиллов"


# ---------- processor ----------

class FakeStorage:
    def __init__(self) -> None:
        self.saved: List[str] = []

    async def save(self, user_id: str, item_id: str, filename: str, data: Any) -> str:
        key = f"{user_id}/{item_id}/{filename}"
        self.saved.append(key)
        return key


class FakeAdapter:
    def __init__(self, name: str, raws_factory) -> None:
        self.name = name
        self._factory = raws_factory

    async def fetch(self, input_data):
        return self._factory(input_data)


class FakeIngest:
    """Mimics IngestManager.find_adapter/store_media without network."""

    def __init__(self, tmp_path: Path, adapter: Optional[FakeAdapter] = None) -> None:
        self.storage = FakeStorage()
        self.adapter = adapter
        self.tmp_path = tmp_path

    async def find_adapter(self, input_data):
        return self.adapter

    async def store_media(self, raw_items, user_id, item_id):
        out = []
        for r in raw_items:
            key = await self.storage.save(user_id, item_id, r.filename, b"x")
            out.append({"key": key, "thumb_key": None, "kind": r.item_type, "mime": r.mime_type, "size": 10})
        return out


def _photo_raw(tmp_path: Path, name: str, source_platform: str = "instagram", description: str = "") -> RawItem:
    p = tmp_path / name
    p.write_bytes(b"img")
    return RawItem(filename=name, mime_type="image/jpeg", item_type="photo", media_path=p,
                   title="Post", description=description, source_platform=source_platform, file_size=3)


def _msg(text: str = "", **kw) -> SimpleNamespace:
    base = dict(text=text or None, caption=None, entities=None, caption_entities=None, photo=None, video=None,
                document=None, animation=None, audio=None, voice=None, forward_origin=None, media_group_id=None,
                message_id=1, chat=SimpleNamespace(id=42))
    base.update(kw)
    return SimpleNamespace(**base)


@pytest_asyncio.fixture
async def env(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def fake_meta(url):
        if url and "github.com" in url:
            return {"github": {"full_name": url.split("github.com/")[1], "description": "A tool", "topics": []}}
        return {"og": {"og_title": "Site " + (url or ""), "og_description": "Useful site"}}

    async def no_llm_extract(**kwargs):
        return None

    async def no_llm_enrich(**kwargs):
        return None

    async def passthrough(url):
        return url

    monkeypatch.setattr(processor_mod, "fetch_url_metadata", fake_meta)
    monkeypatch.setattr(processor_mod, "extract_resources", no_llm_extract)
    monkeypatch.setattr(processor_mod, "resolve_short_url", passthrough)
    monkeypatch.setattr("app.enrich.service.enrich_with_deepseek", no_llm_enrich)
    monkeypatch.setattr("app.enrich.service.generate_embedding", lambda text: _none())

    async with factory() as session:
        user = User(telegram_id=1, username="me")
        session.add(user)
        await session.flush()
        yield session, user
    await engine.dispose()


async def _none():
    return None


async def _items(session) -> List[Item]:
    return list((await session.execute(select(Item).order_by(Item.created_at))).scalars().all())


@pytest.mark.asyncio
async def test_plain_github_link_is_one_repo_without_scraped_images(env, tmp_path):
    session, user = env
    ingest = FakeIngest(tmp_path)
    out = await process_capture(_msg("https://github.com/AetherLabsAI/GameAnything"), None, session, user, ingest=ingest)
    items = await _items(session)
    assert len(items) == 1
    assert items[0].item_type == "repo"
    assert items[0].storage_key is None
    assert items[0].capture_id == out.capture.id
    assert items[0].url_key == "github.com/aetherlabsai/gameanything"
    assert out.capture.kind == "link"
    events = (await session.execute(select(Event))).scalars().all()
    assert [e.action for e in events] == ["added"]


@pytest.mark.asyncio
async def test_carousel_post_is_one_media_item_with_gallery(env, tmp_path):
    session, user = env
    raws = lambda _: [_photo_raw(tmp_path, f"ig_{i}.jpg") for i in range(4)]
    ingest = FakeIngest(tmp_path, FakeAdapter("instagram", raws))
    out = await process_capture(_msg("https://www.instagram.com/p/XYZ/"), None, session, user, ingest=ingest)
    items = await _items(session)
    assert len(items) == 1
    it = items[0]
    assert it.item_type == "media"
    assert it.storage_key.endswith("ig_0.jpg")
    assert len(it.meta_info["gallery"]) == 4
    assert out.capture.kind == "post"


@pytest.mark.asyncio
async def test_forwarded_collection_splits_into_shelves_and_dedups(env, tmp_path, monkeypatch):
    session, user = env

    async def fake_extract(**kwargs):
        urls = kwargs["urls"]
        return ExtractionResult(
            kind="collection",
            resources=[
                ExtractedResource(url=urls[0], name="Repo A", shelf="repo"),
                ExtractedResource(url=urls[1], name="Button", shelf="component"),
                ExtractedResource(url=None, name="Some Tool", shelf="resource"),
            ],
            prompts=[ExtractedPrompt(title="Logo prompt", text="Design a minimal logo for ...")],
            skip_urls=[urls[2]],
        )

    monkeypatch.setattr(processor_mod, "extract_resources", fake_extract)
    text = ("Лучшее за неделю:\n1. Repo A https://github.com/a/repo-a\n2. Button https://21st.dev/x/button\n"
            "3. Some Tool — без ссылки\nПромпт: Design a minimal logo for ...\nПодписывайтесь https://example.com/donate")
    msg = _msg(text, forward_origin=SimpleNamespace(type="channel", chat=SimpleNamespace(title="Design Channel")))
    ingest = FakeIngest(tmp_path)
    out = await process_capture(msg, None, session, user, ingest=ingest)

    items = await _items(session)
    shelves = sorted(i.item_type for i in items)
    assert shelves == ["component", "prompt", "repo", "resource"]
    assert out.capture.kind == "collection"
    assert out.capture.source_name == "Design Channel"
    assert out.counts == {"repo": 1, "component": 1, "resource": 1, "prompt": 1}
    no_url = next(i for i in items if i.title == "Some Tool")
    assert no_url.needs_review is True
    assert all(i.meta_info.get("forwarded_from") == "Design Channel" for i in items)

    # Same repo arrives again from another post: no duplicate, source added
    out2 = await process_capture(_msg("глянь https://github.com/a/repo-a/"), None, session, user, ingest=ingest)
    assert len(await _items(session)) == 4
    assert out2.new_items == [] and len(out2.duplicates) == 1
    repo_item = next(i for i in await _items(session) if i.item_type == "repo")
    assert repo_item.meta_info["capture_ids"] == [out.capture.id, out2.capture.id]


@pytest.mark.asyncio
async def test_screenshot_with_one_link_becomes_resource_with_preview(env, tmp_path):
    session, user = env
    photo_adapter = FakeAdapter("telegram", lambda _: [_photo_raw(tmp_path, "shot.jpg", "telegram")])
    ingest = FakeIngest(tmp_path, photo_adapter)
    msg = _msg(None, caption="Классный сервис https://linear.app #ресурс", photo=[object()])
    out = await process_capture(msg, None, session, user, ingest=ingest)
    items = await _items(session)
    assert len(items) == 1
    it = items[0]
    assert it.item_type == "resource"
    assert it.source_url == "https://linear.app"
    assert it.storage_key.endswith("shot.jpg")
    assert out.capture.platform == "telegram"


@pytest.mark.asyncio
async def test_plain_photo_is_media_and_album_parts_join_one_item(env, tmp_path):
    session, user = env
    counter = {"n": 0}

    def raws(_):
        counter["n"] += 1
        return [_photo_raw(tmp_path, f"p{counter['n']}.jpg", "telegram")]

    ingest = FakeIngest(tmp_path, FakeAdapter("telegram", raws))
    first = _msg(None, caption="референс", photo=[object()], media_group_id="g1", message_id=10)
    second = _msg(None, photo=[object()], media_group_id="g1", message_id=11)
    out1 = await process_capture(first, None, session, user, ingest=ingest)
    out2 = await process_capture(second, None, session, user, ingest=ingest)
    items = await _items(session)
    assert len(items) == 1
    assert items[0].item_type == "media"
    assert out2.appended_to_album is True
    assert len(items[0].meta_info["gallery"]) == 2
    assert out1.capture.kind == "media"


@pytest.mark.asyncio
async def test_text_only_message_becomes_prompt_to_review(env, tmp_path):
    session, user = env
    out = await process_capture(
        _msg("You are a senior product designer. Review this onboarding flow and list 5 problems."),
        None, session, user, ingest=FakeIngest(tmp_path),
    )
    items = await _items(session)
    assert len(items) == 1 and items[0].item_type == "prompt" and items[0].needs_review
    assert out.capture.kind == "text"
    captures = (await session.execute(select(Capture))).scalars().all()
    assert len(captures) == 1


def _tg_photo(uid: str) -> list:
    return [SimpleNamespace(file_unique_id=uid)]


@pytest.mark.asyncio
async def test_same_telegram_photo_sent_again_is_not_duplicated(env, tmp_path):
    session, user = env
    ingest = FakeIngest(tmp_path, FakeAdapter("telegram", lambda _: [_photo_raw(tmp_path, "p.jpg", "telegram")]))
    await process_capture(_msg(None, photo=_tg_photo("AQADxyz"), message_id=1), None, session, user, ingest=ingest)
    again = await process_capture(_msg(None, photo=_tg_photo("AQADxyz"), message_id=2), None, session, user, ingest=ingest)
    other = await process_capture(_msg(None, photo=_tg_photo("AQADother"), message_id=3), None, session, user, ingest=ingest)
    items = await _items(session)
    assert len(items) == 2
    assert items[0].url_key == "tg:AQADxyz"
    assert again.new_items == [] and [i.id for i in again.duplicates] == [items[0].id]
    assert other.new_items


@pytest.mark.asyncio
async def test_album_forwarded_again_from_any_photo_is_not_duplicated(env, tmp_path):
    session, user = env
    n = {"i": 0}

    def raws(_):
        n["i"] += 1
        return [_photo_raw(tmp_path, f"a{n['i']}.jpg", "telegram")]

    ingest = FakeIngest(tmp_path, FakeAdapter("telegram", raws))
    for mid, uid in ((1, "u1"), (2, "u2")):
        await process_capture(_msg(None, photo=_tg_photo(uid), media_group_id="g1", message_id=mid), None, session, user, ingest=ingest)
    # Forwarded again as a new album; the second photo arrives first
    for mid, uid in ((3, "u2"), (4, "u1")):
        await process_capture(_msg(None, photo=_tg_photo(uid), media_group_id="g2", message_id=mid), None, session, user, ingest=ingest)
    items = await _items(session)
    assert len(items) == 1
    assert items[0].meta_info["tg_files"] == ["u1", "u2"]
    assert len(items[0].meta_info["gallery"]) == 2


@pytest.mark.asyncio
async def test_archived_link_sent_again_comes_back_from_archive(env, tmp_path):
    from datetime import datetime, timezone

    session, user = env
    ingest = FakeIngest(tmp_path)
    await process_capture(_msg("https://github.com/owner/repo"), None, session, user, ingest=ingest)
    item = (await _items(session))[0]
    item.archived_at = datetime.now(timezone.utc)
    await session.flush()
    out = await process_capture(_msg("https://github.com/Owner/Repo/"), None, session, user, ingest=ingest)
    assert out.new_items == [] and out.restored == [item]
    assert item.archived_at is None
    assert len(await _items(session)) == 1
