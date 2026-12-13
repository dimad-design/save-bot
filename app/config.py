from __future__ import annotations

import os
from pathlib import Path
from typing import Optional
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
        default=False,
        description="Enable development conveniences like mock auth and Swagger UI test access",
    )
    APP_MODE: str = Field(
        default="sync",
        description="Run mode: 'sync' (pull from Worker), 'all' (API + Bot), 'api' (only FastAPI), 'bot' (only Bot)",
    )

    # Personal single-user allowlist & Mini App
    ALLOWED_TELEGRAM_ID: Optional[int] = Field(
        default=None,
        description="Allowed Telegram user ID (owner of the personal library)",
    )
    WEBAPP_URL: str = Field(
        default="",
        description="Public URL of the Vercel Telegram Mini App",
    )

    # Cloudflare Worker webhook trap (Stage 2 & 3)
    WORKER_URL: str = Field(
        default="",
        description="Base URL of the Cloudflare Worker update queue",
    )
    WORKER_AUTH_TOKEN: str = Field(
        default="",
        description="Bearer token for GET /pending and POST /ack on the Worker",
    )
    WORKER_WEBHOOK_SECRET: str = Field(
        default="",
        description="Secret path/header token for Telegram setWebhook",
    )

    # Enrichment: DeepSeek LLM (Stage 4)
    DEEPSEEK_API_KEY: str = Field(
        default="",
        description="DeepSeek API key for auto-title, summary, item_type, and tags",
    )
    DEEPSEEK_BASE_URL: str = Field(
        default="https://api.deepseek.com",
        description="DeepSeek OpenAI-compatible base URL",
    )
    DEEPSEEK_MODEL: str = Field(
        default="deepseek-chat",
        description="DeepSeek model name",
    )

    # Embeddings: Cloudflare Workers AI (Stage 4b)
    CF_ACCOUNT_ID: str = Field(
        default="",
        description="Cloudflare Account ID for Workers AI",
    )
    CF_AI_TOKEN: str = Field(
        default="",
        description="Cloudflare API token with Workers AI Read/Run permission",
    )
    CF_EMBEDDING_MODEL: str = Field(
        default="@cf/baai/bge-m3",
        description="Cloudflare Workers AI embedding model (1024 dim)",
    )

    # Soft-delete retention & logs
    PURGE_AFTER_DAYS: int = Field(
        default=30,
        description="Number of days after soft delete before purging R2 media objects",
    )
    LOGS_DIR: Path = Field(
        default=BASE_DIR / "data" / "logs",
        description="Directory for sync and launchd logs",
    )

    def ensure_directories(self) -> None:
        """Ensure necessary local storage, temp, and logs directories exist."""
        self.STORAGE_LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        self.TEMP_DIR.mkdir(parents=True, exist_ok=True)
        self.LOGS_DIR.mkdir(parents=True, exist_ok=True)
        (BASE_DIR / "data").mkdir(parents=True, exist_ok=True)


settings = Settings()
