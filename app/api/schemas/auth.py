from __future__ import annotations

from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str


class LinkTokenResponse(BaseModel):
    token: str
    bot_url: str
    expires_in_seconds: int = 300


class AppleAuthRequest(BaseModel):
    identity_token: str
    authorization_code: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None


class UserResponse(BaseModel):
    id: str
    telegram_id: Optional[int] = None
    username: Optional[str] = None
    first_name: Optional[str] = None
    linked_account_id: Optional[str] = None
    created_at: datetime
