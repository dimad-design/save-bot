from __future__ import annotations

from app.config import settings
from app.storage.base import StorageProvider
from app.storage.local import LocalStorageProvider
from app.storage.s3 import S3StorageProvider

_provider: StorageProvider | None = None


def get_storage_provider() -> StorageProvider:
    global _provider
    if _provider is None:
        if settings.STORAGE_BACKEND == "s3" and settings.S3_ACCESS_KEY_ID:
            _provider = S3StorageProvider()
        else:
            _provider = LocalStorageProvider()
    return _provider


__all__ = [
    "StorageProvider",
    "LocalStorageProvider",
    "S3StorageProvider",
    "get_storage_provider",
]
