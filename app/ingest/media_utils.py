from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional
from PIL import Image
from loguru import logger


def parse_duration_seconds(val: Any) -> Optional[int]:
    """
    Parses duration into integer seconds.
    Handles ints, floats, string representations, and ISO 8601 duration strings (e.g. 'PT10S', 'PT1M30S').
    """
    if not val:
        return None
    if isinstance(val, (int, float)):
        return int(val)
    val_str = str(val).strip()
    if val_str.startswith("PT") or val_str.startswith("P"):
        m = re.search(r"(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)", val_str)
        if m:
            hours = int(m.group(1) or 0)
            minutes = int(m.group(2) or 0)
            seconds = float(m.group(3) or 0)
            return int(hours * 3600 + minutes * 60 + seconds)
    try:
        return int(float(val_str))
    except (ValueError, TypeError):
        return None


def get_ffmpeg_bin() -> str:
    """Finds the path to ffmpeg binary."""
    venv_bin = Path("./.venv/bin/ffmpeg").resolve()
    if venv_bin.exists():
        return str(venv_bin)
    return "ffmpeg"


def get_ffprobe_bin() -> str:
    """Finds the path to ffprobe binary."""
    venv_bin = Path("./.venv/bin/ffprobe").resolve()
    if venv_bin.exists():
        return str(venv_bin)
    return "ffprobe"


def probe_video_metadata(video_path: Path) -> Dict[str, Any]:
    """
    Extracts video dimensions (width, height) and duration in seconds using ffprobe.
    """
    if not video_path or not video_path.exists():
        return {"width": None, "height": None, "duration": None}

    ffprobe_bin = get_ffprobe_bin()
    cmd = [
        ffprobe_bin,
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,duration:format=duration",
        "-of", "json",
        str(video_path),
    ]

    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=10)
        if res.returncode == 0:
            data = json.loads(res.stdout)
            streams = data.get("streams", [])
            w, h, d = None, None, None
            if streams:
                w = streams[0].get("width")
                h = streams[0].get("height")
                d = streams[0].get("duration")

            if not d:
                d = data.get("format", {}).get("duration")

            width = int(w) if w else None
            height = int(h) if h else None
            duration = parse_duration_seconds(d)

            return {
                "width": width,
                "height": height,
                "duration": duration,
            }
    except Exception as e:
        logger.warning(f"ffprobe metadata extraction failed for {video_path}: {e}")

    return {"width": None, "height": None, "duration": None}


def ensure_jpeg_thumbnail(
    thumb_path: Optional[Path],
    video_path: Optional[Path] = None,
    max_dimension: int = 320,
) -> Optional[Path]:
    """
    Ensures a video thumbnail is in JPEG format and within Telegram Bot API limits (max width/height <= 320).
    If thumb_path exists:
      - Converts .webp / .png or oversized images to JPEG format with max dimensions <= max_dimension.
    If thumb_path does not exist and video_path is provided:
      - Extracts frame 1 (or frame 0) from video_path via ffmpeg and resizes to JPEG.
    """
    # 1. Try existing thumbnail
    if thumb_path and thumb_path.exists():
        try:
            target_jpg = thumb_path.with_suffix(".jpg")
            with Image.open(thumb_path) as im:
                needs_resize = im.width > max_dimension or im.height > max_dimension
                needs_convert = im.format != "JPEG"

                if not needs_resize and not needs_convert and thumb_path == target_jpg:
                    return thumb_path

                rgb_im = im.convert("RGB")
                if needs_resize:
                    rgb_im.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)

                tmp_target = thumb_path.parent / f"conv_{target_jpg.name}"
                rgb_im.save(tmp_target, "JPEG", quality=85, optimize=True)
                if thumb_path.exists() and thumb_path != target_jpg:
                    try:
                        thumb_path.unlink()
                    except Exception:
                        pass
                tmp_target.replace(target_jpg)
                return target_jpg
        except Exception as e:
            logger.warning(f"Could not convert existing thumbnail {thumb_path} to JPEG: {e}")

    # 2. Generate thumbnail directly from video using ffmpeg
    if video_path and video_path.exists():
        try:
            ffmpeg_bin = get_ffmpeg_bin()
            target_jpg = video_path.parent / f"{video_path.stem}_thumb.jpg"
            # Extract frame at 1s (or 0s)
            cmd = [
                ffmpeg_bin,
                "-y",
                "-ss", "00:00:01",
                "-i", str(video_path),
                "-vframes", "1",
                str(target_jpg),
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8)
            if res.returncode != 0 or not target_jpg.exists() or target_jpg.stat().st_size == 0:
                # Retry at 0s for very short videos
                cmd[2] = "00:00:00"
                res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8)

            if target_jpg.exists() and target_jpg.stat().st_size > 0:
                with Image.open(target_jpg) as im:
                    rgb_im = im.convert("RGB")
                    rgb_im.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)
                    rgb_im.save(target_jpg, "JPEG", quality=85, optimize=True)
                return target_jpg
        except Exception as e:
            logger.warning(f"Failed to generate video thumbnail from {video_path}: {e}")

    return None
