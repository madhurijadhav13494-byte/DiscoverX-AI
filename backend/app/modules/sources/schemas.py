from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

ConnectorType = Literal["rss", "atom", "api"]


def _validate_http_url(value: str) -> str:
    trimmed = value.strip()
    if not trimmed.startswith(("https://", "http://")):
        raise ValueError("endpoint_url must use http:// or https://")
    return trimmed


class CreateSourceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    connector_type: ConnectorType
    endpoint_url: str = Field(min_length=8, max_length=2048)
    poll_interval_seconds: int = Field(default=900, ge=60, le=86400)
    poll_schedule: str = Field(default="*/15 * * * *", min_length=1, max_length=100)
    is_active: bool = True
    config_json: dict[str, Any] = Field(default_factory=dict)

    @field_validator("endpoint_url")
    @classmethod
    def check_endpoint_url(cls, value: str) -> str:
        return _validate_http_url(value)


class UpdateSourceRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    connector_type: ConnectorType | None = None
    endpoint_url: str | None = Field(default=None, min_length=8, max_length=2048)
    poll_interval_seconds: int | None = Field(default=None, ge=60, le=86400)
    poll_schedule: str | None = Field(default=None, min_length=1, max_length=100)
    is_active: bool | None = None
    config_json: dict[str, Any] | None = None

    @field_validator("endpoint_url")
    @classmethod
    def check_endpoint_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_http_url(value)


class SourceSummary(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    connector_type: str
    endpoint_url: str
    poll_interval_seconds: int
    poll_schedule: str
    is_active: bool
    config_json: dict[str, Any]
    last_polled_at: datetime | None
    next_poll_at: datetime | None
    last_test_status: str | None
    last_test_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class SourceTestResponse(BaseModel):
    source_id: uuid.UUID
    status: Literal["ok", "error"]
    http_status: int | None
    connector_type: str
    items_detected: int
    latency_ms: int
    message: str


class IngestSourceRequest(BaseModel):
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=255)
    raw_content: str | None = None
    content_type: str | None = Field(default=None, max_length=100)


class IngestionRunSummary(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    source_id: uuid.UUID
    idempotency_key: str
    status: str
    fetched_count: int
    new_count: int
    duplicate_count: int
    error_message: str | None
    started_at: datetime
    completed_at: datetime | None


class RawPayloadSummary(BaseModel):
    id: uuid.UUID
    ingestion_run_id: uuid.UUID
    source_id: uuid.UUID
    external_id: str | None
    content_type: str
    payload_hash: str
    storage_key: str | None
    fetched_at: datetime


class NormalizedArticleSummary(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    source_id: uuid.UUID
    raw_payload_id: uuid.UUID | None
    canonical_url: str
    title: str
    content_text: str
    publisher: str
    author: str | None
    published_at: datetime | None
    is_duplicate: bool
    duplicate_of_id: uuid.UUID | None
    duplicate_match_type: str | None
    duplicate_score: float | None
    created_at: datetime
