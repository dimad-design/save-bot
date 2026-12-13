from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional, Union
import aiofiles
from loguru import logger

from app.storage.base import StorageProvider
from app.config import settings


class LocalStorageProvider(StorageProvider):
    """Stores files on the local filesystem. Ideal for development, testing, and single-server deploys."""

    def __init__(self, root_dir: Optional[Path] = None) -> None:
        self.root_dir = Path(root_dir or settings.STORAGE_LOCAL_DIR)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    async def save(
        self,
        user_id: str,
        item_id: str,
        filename: str,
        data: Union[bytes, Path],
    ) -> str:
        clean_filename = Path(filename).name
        relative_key = f"{user_id}/{item_id}/{clean_filename}"
        target_path = self.root_dir / relative_key
        target_path.parent.mkdir(parents=True, exist_ok=True)

        if isinstance(data, Path):
            # Move or copy existing file
            shutil.copy2(data, target_path)
        else:
            async with aiofiles.open(target_path, "wb") as f:
                await f.write(data)

        logger.debug(f"Saved local file: {target_path} (key: {relative_key})")
        return relative_key

    async def get_file_path(self, storage_key: str) -> Optional[Path]:
        target_path = self.root_dir / storage_key
        if target_path.exists():
            return target_path
        return None

    async def get_url(self, storage_key: str, expires_in: int = 3600) -> str:
        # For local storage, returns local file URI or relative path
        target_path = self.root_dir / storage_key
        return f"file://{target_path.resolve()}"

    async def delete(self, storage_key: str) -> bool:
        target_path = self.root_dir / storage_key
        try:
            if target_path.exists():
                target_path.unlink()
                # Clean up parent directory if empty
                parent = target_path.parent
                if parent.exists() and not any(parent.iterdir()):
                    parent.rmdir()
                return True
            return False
        except Exception as e:
            logger.error(f"Failed to delete local file {storage_key}: {e}")
            return False
