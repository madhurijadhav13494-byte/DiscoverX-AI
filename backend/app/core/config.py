from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded and validated from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="DiscoverX AI", min_length=1)
    environment: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = False
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, ge=1, le=65535)

    database_url: str = Field(
        default="postgresql://discoverx:discoverx@postgres:5432/discoverx",
        min_length=1,
    )
    redis_url: str = Field(
        default="redis://redis:6379/0",
        min_length=1,
    )
    redis_connect_timeout_seconds: float = Field(default=2.0, gt=0.0, le=30.0)
    redis_socket_timeout_seconds: float = Field(default=2.0, gt=0.0, le=30.0)

    minio_endpoint: str = Field(default="minio:9000", min_length=1)
    minio_access_key: str = Field(default="minioadmin", min_length=1)
    minio_secret_key: str = Field(default="minioadmin", min_length=1)
    minio_secure: bool = False
    minio_bucket: str = Field(default="discoverx-media", min_length=1)
    s3_region: str = Field(default="us-east-1", min_length=1)
    s3_timeout_seconds: float = Field(default=2.0, gt=0.0, le=60.0)

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    rate_limit_enabled: bool = True
    rate_limit_requests: int = Field(default=1000, ge=1)
    rate_limit_window_seconds: int = Field(default=60, ge=1)

    jwt_secret_key: str = Field(
        default="dev-insecure-change-me-in-production-32bytes",
        min_length=16,
    )
    jwt_algorithm: str = Field(default="HS256", min_length=1)
    jwt_access_token_expire_minutes: int = Field(default=60, ge=1)

    log_level: str = Field(default="INFO", min_length=1)
    log_json: bool = True
    otel_enabled: bool = True

    video_default_render_provider: Literal["template", "generative_ai"] = "template"
    video_generative_provider_enabled: bool = False
    video_generative_provider_name: str = Field(default="runway-gen3", min_length=1)

    billing_webhook_secret: str = Field(
        default="dev-billing-webhook-secret-change-me",
        min_length=16,
    )

    ingestion_poll_interval_seconds: float = Field(default=60.0, gt=0.0, le=86400.0)
    ingestion_retry_interval_seconds: float = Field(default=60.0, gt=0.0, le=86400.0)
    ingestion_default_max_retries: int = Field(default=3, ge=0, le=20)
    embedding_model_name: str = Field(default="all-MiniLM-L6-v2", min_length=1)
    embedding_use_sentence_transformers: bool = False

    openrouter_api_key: str | None = None
    openrouter_base_url: str = Field(default="https://openrouter.ai/api/v1", min_length=1)
    ai_default_model: str = Field(default="openai/gpt-4o-mini", min_length=1)
    ai_fallback_models: list[str] = Field(
        default_factory=lambda: ["anthropic/claude-3.5-haiku", "google/gemini-2.0-flash-001"]
    )
    ai_request_timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    ai_max_retries: int = Field(default=2, ge=0, le=5)

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        if not value.startswith(("postgresql://", "postgresql+psycopg://", "postgres://")):
            raise ValueError("database_url must be a PostgreSQL connection URI")
        return value

    @field_validator("redis_url")
    @classmethod
    def validate_redis_url(cls, value: str) -> str:
        if not value.startswith(("redis://", "rediss://")):
            raise ValueError("redis_url must start with redis:// or rediss://")
        return value


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
