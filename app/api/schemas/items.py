from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class ItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    title: Optional[str] = None
    description: Optional[str] = None
    item_type: str
    source_platform: str
    source_url: Optional[str] = None
    file_size: int
    mime_type: str
    status: str
    created_at: datetime
    media_url: str
    thumb_url: Optional[str] = None
    collection_ids: List[str] = Field(default_factory=list)
    metadata: Optional[Dict[str, Any]] = None


class ItemUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=300)
    description: Optional[str] = Field(default=None, max_length=2000)
