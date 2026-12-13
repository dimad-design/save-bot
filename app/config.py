from __future__ import annotations

import os
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Telegram Bot
    BOT_TOKEN: str = Field(default="", description="Telegram Bot API Token")

    # Database
    DATABASE_URL: str = Field(
        default="sqlite+aiosqlite:///./data/library.db",
        description="Async SQLAlchemy database URL (SQLite or PostgreSQL)",
    )

    # Storage
    STORAGE_BACKEND: str = Field(
        default="local",
        description="Storage provider backend: 'local' or 's3'",
    )
    STORAGE_LOCAL_DIR: Path = Field(
        default=BASE_DIR / "data" / "media",
        description="Local media storage root path",
    )
    TEMP_DIR: Path = Field(
        default=BASE_DIR / "data" / "temp",
        description="Temporary directory for downloads",
    )

    # S3 / Cloudflare R2 Settings
    S3_ENDPOINT_URL: str = Field(default="", description="S3 / R2 Endpoint URL")
    S3_ACCESS_KEY_ID: str = Field(default="", description="S3 Access Key ID")
    S3_SECRET_ACCESS_KEY: str = Field(default="", description="S3 Secret Access Key")
    S3_BUCKET_NAME: str = Field(default="save-bot-media", description="S3 Bucket name")
    S3_REGION: str = Field(default="auto", description="S3 Region name")

    # Bot behavior
    SEND_MEDIA_TO_CHAT: bool = Field(
        default=True,
        description="Send downloaded media back to the user chat (saveasbot UX)",
    )
    MAX_FILE_SIZE_MB: int = Field(
        default=50,
        description="Max file size in megabytes to process / upload via Telegram Bot API",
    )
    LOG_LEVEL: str = Field(default="INFO", description="Loguru logging level")

    # FastAPI Server & Auth
    API_HOST: str = Field(default="0.0.0.0", description="API host")
    API_PORT: int = Field(default=8000, description="API port")
    JWT_SECRET: str = Field(
        default="save-bot-content-library-secret-key-change-in-production",
        description="JWT Secret key",
    )
    JWT_ALGORITHM: str = Field(default="HS256", description="JWT Algorithm")
    JWT_EXPIRES_DAYS: int = Field(default=30, description="JWT expiration in days")
    DEV_MODE: bool = Field(
        default=True,
        description="Enable development conveniences like mock auth and Swagger UI test access",
    )
    APP_MODE: str = Field(
        default="all",
        description="Run mode: 'all' (API + Bot in background), 'api' (only FastAPI), 'bot' (only Bot)",
    )

    def ensure_directories(self) -> None:
        """Ensure necessary local storage and temp directories exist."""
        self.STORAGE_LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        self.TEMP_DIR.mkdir(parents=True, exist_ok=True)
        (BASE_DIR / "data").mkdir(parents=True, exist_ok=True)


settings = Settings()
