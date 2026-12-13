from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.api.dependencies import get_current_user, get_db_session
from app.api.auth import create_access_token, generate_link_token
from app.api.schemas.auth import AppleAuthRequest, LinkTokenResponse, TokenResponse, UserResponse
from app.db.models import User
from app.db.repository import Repository
from app.config import settings

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/link-token", response_model=LinkTokenResponse)
async def get_telegram_link_token(
    current_user: User = Depends(get_current_user),
) -> LinkTokenResponse:
    """
    Generate a short-lived signed link token for the iOS mobile app.
    The iOS app opens `https://t.me/<bot_username>?start=<token>` to link the Telegram user account.
    """
    token = generate_link_token(user_id=current_user.id)
    # The bot username
    bot_username = "savenow4later_bot"
    bot_url = f"https://t.me/{bot_username}?start={token}"
    return LinkTokenResponse(
        token=token,
        bot_url=bot_url,
        expires_in_seconds=600,
    )


@router.post("/apple", response_model=TokenResponse)
async def auth_apple(
    payload: AppleAuthRequest,
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """
    Authenticate via Sign in with Apple identity token.
    Issues a JWT access token for future API requests.
    """
    # In production, verify Apple JWT with Apple's public keys
    # For MVP / Dev mode, use identity_token or sub as apple_user_id
    apple_sub = payload.identity_token[:64]

    stmt = select(User).where(User.linked_account_id == apple_sub)
    user = (await session.execute(stmt)).scalar_one_or_none()

    if not user:
        repo = Repository(session)
        # Create user with apple_sub
        import uuid
        user = User(
            id=str(uuid.uuid4()),
            telegram_id=int(uuid.uuid4().int % 1000000000),
            first_name=payload.first_name or "Apple User",
            last_name=payload.last_name,
            linked_account_id=apple_sub,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

    token = create_access_token(user_id=user.id)
    return TokenResponse(access_token=token, user_id=user.id)


@router.get("/me", response_model=UserResponse)
async def get_me(
    current_user: User = Depends(get_current_user),
) -> UserResponse:
    """Get profile information of the authenticated user."""
    return UserResponse(
        id=current_user.id,
        telegram_id=current_user.telegram_id,
        username=current_user.username,
        first_name=current_user.first_name,
        linked_account_id=current_user.linked_account_id,
        created_at=current_user.created_at,
    )
