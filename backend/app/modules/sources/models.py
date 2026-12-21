from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator, UserDefinedType

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin

EMBEDDING_DIMENSIONS = 64


class _PgVectorType(UserDefinedType):
    """Minimal PostgreSQL pgvector column type declaration."""

    cache_ok = True

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **kw: Any) -> str:
        return f"vector({self.dimensions})"


class EmbeddingVector(TypeDecorator):
    """Cross-dialect vector column: pgvector(64) on PostgreSQL, JSON text on SQLite."""

    impl = Text
    cache_ok = True

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(_PgVectorType(self.dimensions))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value: list[float] | None, dialect: Any) -> str | None:
        if value is None:
            return None
        if dialect.name == "postgresql":
            formatted = ",".join(f"{float(v):.6f}" for v in value)
            return f"[{formatted}]"
        return json.dumps([float(v) for v in value])

    def process_result_value(self, value: Any, dialect: Any) -> list[float] | None:
        if value is None:
            return None
        if isinstance(value, list):
            return [float(v) for v in value]
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None
            return [float(v) for v in json.loads(stripped)]
        return None


class Source(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Registered content/data source with connector configuration and polling schedule."""

    __tablename__ = "sources"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    connector_type: Mapped[str] = mapped_column(String(32), nullable=False)
    endpoint_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    poll_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=900)
    poll_schedule: Mapped[str] = mapped_column(String(100), nullable=False, default="*/15 * * * *")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_poll_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    last_test_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_identity: Mapped[str] = mapped_column(String(100), nullable=False, default="custom_rss")
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unverified"
    )
    health_status: Mapped[str] = mapped_column(String(32), nullable=False, default="healthy")
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )

    runs: Mapped[list[IngestionRun]] = relationship(back_populates="source")


class IngestionRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Recorded execution of a source ingestion poll with idempotency enforcement."""

    __tablename__ = "ingestion_runs"
    __table_args__ = (
        UniqueConstraint(
            "source_id",
            "idempotency_key",
            name="uq_ingestion_runs_source_idempotency",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="running")
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fetched_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retry_of_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ingestion_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    outcome: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    source: Mapped[Source] = relationship(back_populates="runs")
    raw_payloads: Mapped[list[RawPayload]] = relationship(back_populates="ingestion_run")


class RawPayload(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Unmodified raw payload captured during an ingestion run."""

    __tablename__ = "raw_payloads"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ingestion_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ingestion_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    external_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    content_type: Mapped[str] = mapped_column(
        String(100), nullable=False, default="application/json"
    )
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    raw_body: Mapped[str] = mapped_column(Text, nullable=False)
    storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    ingestion_run: Mapped[IngestionRun] = relationship(back_populates="raw_payloads")


class NormalizedArticle(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Normalized article stored separately from raw payloads with duplicate links."""

    __tablename__ = "normalized_articles"
    __table_args__ = (
        Index("ix_normalized_articles_ws_url_hash", "workspace_id", "canonical_url_hash"),
        Index("ix_normalized_articles_ws_content_hash", "workspace_id", "content_hash"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    raw_payload_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("raw_payloads.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    canonical_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    canonical_url_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    content_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    publisher: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    author: Mapped[str | None] = mapped_column(String(255), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(
        EmbeddingVector(EMBEDDING_DIMENSIONS),
        nullable=True,
    )
    is_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("normalized_articles.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    duplicate_match_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    duplicate_score: Mapped[float | None] = mapped_column(Float, nullable=True)


class DiscoveryEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Clustered discovery event grouping duplicate articles with per-source attribution."""

    __tablename__ = "discovery_events"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    primary_article_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("normalized_articles.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    categories: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    entities: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    earliest_published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    latest_published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    source_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    article_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    primary_category: Mapped[str] = mapped_column(
        String(100), nullable=False, default="AI", index=True
    )
    importance_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, index=True)
    trending_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, index=True)
    content_opportunity_score: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0, index=True
    )
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    classified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(
        EmbeddingVector(EMBEDDING_DIMENSIONS),
        nullable=True,
    )

    attributions: Mapped[list[EventAttribution]] = relationship(
        back_populates="discovery_event",
        cascade="all, delete-orphan",
        order_by="EventAttribution.created_at.asc()",
    )


class EventAttribution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Preserved per-source attribution for an article clustered into a discovery event."""

    __tablename__ = "event_attributions"
    __table_args__ = (
        UniqueConstraint(
            "discovery_event_id",
            "article_id",
            name="uq_event_attributions_event_article",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    discovery_event_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("discovery_events.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    article_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("normalized_articles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    publisher: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_identity: Mapped[str] = mapped_column(String(100), nullable=False, default="custom_rss")
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unverified"
    )
    match_type: Mapped[str] = mapped_column(String(32), nullable=False, default="primary")
    match_score: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)

    discovery_event: Mapped[DiscoveryEvent] = relationship(back_populates="attributions")
