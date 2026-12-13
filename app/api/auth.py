from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
import jwt
from loguru import logger

from app.config import settings


def create_access_token(user_id: str, extra_claims: Optional[Dict[str, Any]] = None) -> str:
    """Create signed JWT access token."""
    expire = datetime.now(timezone.utc) + timedelta(days=settings.JWT_EXPIRES_DAYS)
    payload = {
        "sub": user_id,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        **(extra_claims or {}),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """Decode and validate JWT access token."""
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as e:
        logger.debug(f"JWT decode error: {e}")
        return None


def generate_link_token(user_id: str) -> str:
    """Create short-lived signed token for linking Telegram user to app user (TTL 10 min)."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=10)
    payload = {
        "type": "telegram_link",
        "sub": user_id,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def verify_link_token(token: str) -> Optional[str]:
    """Verify linking token and extract user_id."""
    payload = decode_access_token(token)
    if not payload:
        return None
    if payload.get("type") != "telegram_link":
        return None
    return payload.get("sub")
