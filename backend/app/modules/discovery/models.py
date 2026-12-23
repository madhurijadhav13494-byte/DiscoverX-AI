from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Category(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Canonical discovery topic category."""

    __tablename__ = "categories"

    slug: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")


class ArticleCategory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Many-to-many link between normalized articles and categories."""

    __tablename__ = "article_categories"
    __table_args__ = (
        UniqueConstraint("article_id", "category_id", name="uq_article_categories_art_cat"),
    )

    article_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("normalized_articles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("categories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)


class EventSource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-source attribution link between a discovery event, source, and article."""

    __tablename__ = "event_sources"
    __table_args__ = (
        UniqueConstraint("discovery_event_id", "article_id", name="uq_event_sources_event_article"),
    )

    discovery_event_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("discovery_events.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    article_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("normalized_articles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    publisher: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    match_type: Mapped[str] = mapped_column(String(32), nullable=False, default="primary")
    match_score: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)


class TechnologyEntity(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Normalized technology entity extracted from discovery articles and events."""

    __tablename__ = "technology_entities"

    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, default="technology")


class EventEntity(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Many-to-many link between discovery events and technology entities."""

    __tablename__ = "event_entities"
    __table_args__ = (
        UniqueConstraint("discovery_event_id", "entity_id", name="uq_event_entities_evt_ent"),
    )

    discovery_event_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("discovery_events.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("technology_entities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)


class DiscoveryScore(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persisted importance, trending, and opportunity scores with preserved breakdowns."""

    __tablename__ = "discovery_scores"

    discovery_event_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("discovery_events.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    importance_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    trending_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    content_opportunity_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    importance_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    trending_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    opportunity_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    scored_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )


class UserPreference(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-user discovery personalization preferences within a workspace."""

    __tablename__ = "user_preferences"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_user_preferences_ws_user"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    preferred_categories: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    muted_categories: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    muted_sources: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    min_importance_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    digest_frequency: Mapped[str] = mapped_column(String(32), nullable=False, default="daily")
    alerts_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class UserTopic(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """User-followed topic with weight and active status for discovery personalization."""

    __tablename__ = "user_topics"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", "topic", name="uq_user_topics_ws_user_topic"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    topic: Mapped[str] = mapped_column(String(120), nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SavedDiscovery(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """User-bookmarked discovery event with optional notes and tags."""

    __tablename__ = "saved_discoveries"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "user_id",
            "discovery_event_id",
            name="uq_saved_discoveries_ws_user_event",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    discovery_event_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("discovery_events.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)


class DiscoveryAlert(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Personalized discovery alert triggered for a user in a workspace."""

    __tablename__ = "discovery_alerts"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    discovery_event_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("discovery_events.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    topic: Mapped[str | None] = mapped_column(String(120), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(32), nullable=False, default="normal")
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
