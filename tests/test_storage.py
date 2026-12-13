import pytest
from pathlib import Path
import shutil

from app.storage.local import LocalStorageProvider


@pytest.mark.asyncio
async def test_local_storage_lifecycle(tmp_path: Path):
    storage = LocalStorageProvider(root_dir=tmp_path)

    user_id = "user-123"
    item_id = "item-456"
    filename = "test_video.mp4"
    sample_data = b"sample video bytes"

    # 1. Save bytes
    key = await storage.save(user_id=user_id, item_id=item_id, filename=filename, data=sample_data)
    assert key == f"{user_id}/{item_id}/{filename}"

    # 2. Get file path
    file_path = await storage.get_file_path(key)
    assert file_path is not None
    assert file_path.exists()
    assert file_path.read_bytes() == sample_data

    # 3. Get URL
    url = await storage.get_url(key)
    assert "file://" in url

    # 4. Save from existing Path
    source_file = tmp_path / "source.jpg"
    source_file.write_bytes(b"image bytes")
    key2 = await storage.save(user_id=user_id, item_id=item_id, filename="thumb.jpg", data=source_file)
    path2 = await storage.get_file_path(key2)
    assert path2 is not None
    assert path2.read_bytes() == b"image bytes"

    # 5. Delete
    deleted = await storage.delete(key)
    assert deleted is True
    assert (await storage.get_file_path(key)) is None
