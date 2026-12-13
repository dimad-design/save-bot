import pytest
import subprocess
from pathlib import Path
from PIL import Image

from app.ingest.adapters.social import SocialMediaAdapter
from app.ingest.media_utils import probe_video_metadata, ensure_jpeg_thumbnail, get_ffmpeg_bin, get_ffprobe_bin, parse_duration_seconds
from app.bot.handlers.links import _build_caption
from app.db.models import Item
from app.ingest.base import RawItem


def test_youtube_platform_detection():
    adapter = SocialMediaAdapter()
    
    # Standard YouTube video links
    assert adapter._detect_platform("https://www.youtube.com/watch?v=qK7WYCMvjUw") == "youtube"
    assert adapter._detect_platform("https://youtu.be/qK7WYCMvjUw") == "youtube"
    assert adapter._detect_platform("https://youtube.com/watch?v=abc123xyz") == "youtube"
    
    # Shorts links
    assert adapter._detect_platform("https://www.youtube.com/shorts/3dZ_nO2l6Yg") == "youtube_shorts"
    assert adapter._detect_platform("https://youtube.com/shorts/abc123xyz") == "youtube_shorts"


def test_youtube_caption_naming():
    # Regular YouTube video
    item_yt = Item(
        id="yt-1",
        user_id="user-1",
        title="Widescreen Tech Video",
        description="Detailed review of new tech",
        item_type="video",
        storage_key="user-1/yt-1/video.mp4",
        source_platform="youtube",
        file_size=1024 * 1024 * 35,
    )
    caption_yt = _build_caption(item_yt)
    assert "YouTube" in caption_yt
    assert "YouTube Shorts" not in caption_yt
    assert "💾 <b>Сохранено:</b> YouTube" in caption_yt

    # YouTube Shorts video
    item_shorts = Item(
        id="shorts-1",
        user_id="user-1",
        title="Quick Lifehack",
        description="Quick vertical hack",
        item_type="video",
        storage_key="user-1/shorts-1/video.mp4",
        source_platform="youtube_shorts",
        file_size=1024 * 1024 * 8,
    )
    caption_shorts = _build_caption(item_shorts)
    assert "YouTube Shorts" in caption_shorts
    assert "💾 <b>Сохранено:</b> YouTube Shorts" in caption_shorts


def test_video_metadata_probe_and_thumbnail(tmp_path: Path):
    ffmpeg = get_ffmpeg_bin()
    ffprobe = get_ffprobe_bin()

    # Create a 2-second 1280x720 16:9 test video using ffmpeg
    test_video = tmp_path / "widescreen.mp4"
    cmd = [
        ffmpeg, "-y",
        "-f", "lavfi", "-i", "testsrc=duration=2:size=1280x720:rate=30",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        str(test_video),
    ]
    subprocess.run(cmd, check=True, capture_output=True)

    # 1. Test probe_video_metadata
    meta = probe_video_metadata(test_video)
    assert meta["width"] == 1280
    assert meta["height"] == 720
    assert meta["duration"] == 2

    # 2. Test generating thumbnail from video when none exists
    thumb_path = ensure_jpeg_thumbnail(None, test_video)
    assert thumb_path is not None
    assert thumb_path.exists()
    assert thumb_path.suffix == ".jpg"

    with Image.open(thumb_path) as im:
        assert im.format == "JPEG"
        # Max dimension must not exceed 320 for Telegram Bot API
        assert max(im.width, im.height) <= 320
        # Aspect ratio should preserve 16:9 (320x180)
        assert im.width == 320
        assert im.height == 180


def test_thumbnail_webp_conversion(tmp_path: Path):
    # Create a dummy 800x600 WebP image
    webp_path = tmp_path / "sample.webp"
    im = Image.new("RGB", (800, 600), color="blue")
    im.save(webp_path, "WEBP")

    # Convert to JPEG thumbnail
    thumb = ensure_jpeg_thumbnail(webp_path)
    assert thumb is not None
    assert thumb.suffix == ".jpg"
    assert thumb.exists()

    with Image.open(thumb) as im_conv:
        assert im_conv.format == "JPEG"
        assert max(im_conv.width, im_conv.height) <= 320
        assert im_conv.size == (320, 240)


def test_parse_duration_seconds():
    assert parse_duration_seconds("PT10S") == 10
    assert parse_duration_seconds("PT1M30S") == 90
    assert parse_duration_seconds("PT1H2M3S") == 3723
    assert parse_duration_seconds(42) == 42
    assert parse_duration_seconds("15.5") == 15
    assert parse_duration_seconds(None) is None
    assert parse_duration_seconds("") is None
