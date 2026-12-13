from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class RawItem:
    """Represents an extracted piece of media ready for storage and database insertion."""

    filename: str
    mime_type: str
    item_type: str  # "video", "photo", "gallery", "document", "audio"
    media_bytes: Optional[bytes] = None
    media_path: Optional[Path] = None
    media_url: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    source_url: Optional[str] = None
    source_platform: str = "direct"
    thumb_bytes: Optional[bytes] = None
    thumb_path: Optional[Path] = None
    file_size: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def cleanup(self) -> None:
        """Remove temporary files if they exist."""
        if self.media_path and self.media_path.exists():
            try:
                self.media_path.unlink()
            except Exception:
                pass
        if self.thumb_path and self.thumb_path.exists():
            try:
                self.thumb_path.unlink()
            except Exception:
                pass


@dataclass
class IngestInput:
    """Input payload to be evaluated by SourceAdapters."""

    url: Optional[str] = None
    message: Optional[Any] = None  # aiogram types.Message
    bot: Optional[Any] = None      # aiogram Bot
    user_id: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)


class SourceAdapter(ABC):
    """Abstract adapter for extracting media from a specific source."""

    name: str = "base"

    @abstractmethod
    async def can_handle(self, input_data: IngestInput) -> bool:
        """Return True if this adapter is capable of handling the input."""
        ...

    @abstractmethod
    async def fetch(self, input_data: IngestInput) -> List[RawItem]:
        """Fetch/extract media and metadata into a list of RawItems."""
        ...
