from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional, Union


class StorageProvider(ABC):
    """Abstract storage provider interface (local disk or S3/Cloudflare R2)."""

    @abstractmethod
    async def save(
        self,
        user_id: str,
        item_id: str,
        filename: str,
        data: Union[bytes, Path],
    ) -> str:
        """Save media data and return storage_key."""
        ...

    @abstractmethod
    async def get_file_path(self, storage_key: str) -> Optional[Path]:
        """Return local filesystem path if available, or None if remote."""
        ...

    @abstractmethod
    async def get_url(self, storage_key: str, expires_in: int = 3600) -> str:
        """Generate download URL or presigned URL for the storage key."""
        ...

    @abstractmethod
    async def delete(self, storage_key: str) -> bool:
        """Delete file by storage key."""
        ...
