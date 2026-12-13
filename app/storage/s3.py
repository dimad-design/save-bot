from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional, Union
from loguru import logger

from app.storage.base import StorageProvider
from app.config import settings


class S3StorageProvider(StorageProvider):
    """Stores files in S3-compatible object storage (Cloudflare R2, AWS S3, MinIO)."""

    def __init__(self) -> None:
        self.endpoint_url = settings.S3_ENDPOINT_URL
        self.access_key_id = settings.S3_ACCESS_KEY_ID
        self.secret_access_key = settings.S3_SECRET_ACCESS_KEY
        self.bucket_name = settings.S3_BUCKET_NAME
        self.region = settings.S3_REGION

        try:
            import boto3
            self._session = boto3.session.Session()
            self._client = self._session.client(
                "s3",
                endpoint_url=self.endpoint_url or None,
                aws_access_key_id=self.access_key_id,
                aws_secret_access_key=self.secret_access_key,
                region_name=self.region,
            )
        except ImportError:
            self._client = None
            logger.warning("boto3 is not installed. S3StorageProvider will not be able to upload to S3.")

    async def save(
        self,
        user_id: str,
        item_id: str,
        filename: str,
        data: Union[bytes, Path],
    ) -> str:
        clean_filename = Path(filename).name
        storage_key = f"{user_id}/{item_id}/{clean_filename}"

        if not self._client:
            raise RuntimeError("boto3 is not installed; cannot save to S3.")

        def _upload():
            if isinstance(data, Path):
                with open(data, "rb") as f:
                    self._client.upload_fileobj(f, self.bucket_name, storage_key)
            else:
                self._client.put_object(Bucket=self.bucket_name, Key=storage_key, Body=data)

        await asyncio.to_thread(_upload)
        logger.info(f"Uploaded to S3: s3://{self.bucket_name}/{storage_key}")
        return storage_key

    async def get_file_path(self, storage_key: str) -> Optional[Path]:
        return None

    async def get_url(self, storage_key: str, expires_in: int = 3600) -> str:
        if not self._client:
            return ""

        def _get_presigned():
            return self._client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket_name, "Key": storage_key},
                ExpiresIn=expires_in,
            )

        return await asyncio.to_thread(_get_presigned)

    async def delete(self, storage_key: str) -> bool:
        if not self._client:
            return False

        def _delete():
            self._client.delete_object(Bucket=self.bucket_name, Key=storage_key)

        try:
            await asyncio.to_thread(_delete)
            return True
        except Exception as e:
            logger.error(f"Failed to delete {storage_key} from S3: {e}")
            return False
