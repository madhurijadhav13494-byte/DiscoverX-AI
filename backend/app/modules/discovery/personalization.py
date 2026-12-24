from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BadRequestError, NotFoundError
from app.db.session import get_db
from app.modules.discoveries.models import DiscoveryInteraction, TopicFollow
from app.modules.discoveries.schemas import DiscoveryCardSummary, DiscoveryInteractionResponse
from app.modules.discoveries.service import (
    get_workspace_discovery_or_404,
    serialize_discovery_card,
)
from app.modules.discovery.models import (
    DiscoveryAlert,
    SavedDiscovery,
    UserPreference,
    UserTopic,
)
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext
from app.modules.sources.models import DiscoveryEvent

router = APIRouter(
    prefix="/api/v1/discovery/personalization",
    tags=["discovery-personalization"],
)


class UserPreferencePayload(BaseModel):
    preferred_categories: list[str] = Field(default_factory=list)
    muted_categories: list[str] = Field(default_factory=list)
    muted_sources: list[str] = Field(default_factory=list)
    min_importance_score: float = Field(default=0.0, ge=0.0, le=1.0)
    digest_frequency: Literal["realtime", "daily", "weekly", "off"] = "daily"
    alerts_enabled: bool = True


class UserPreferenceResponse(UserPreferencePayload):
    id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    updated_at: datetime


class UserTopicRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=120)
    weight: float = Field(default=1.0, ge=0.1, le=5.0)


class UserTopicResponse(BaseModel):
    id: uuid.UUID
    topic: str
    weight: float
    is_active: bool
    created_at: datetime


class SaveDiscoveryRequest(BaseModel):
    note: str | None = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list)


class SavedDiscoveryItem(BaseModel):
    id: uuid.UUID
    discovery_event_id: uuid.UUID
    note: str | None
    tags: list[str]
    created_at: datetime
    discovery: DiscoveryCardSummary


class RecommendationFeedResponse(BaseModel):
    items: list[DiscoveryCardSummary]
    total_count: int
    applied_rules: list[str]


class DiscoveryAlertResponse(BaseModel):
    id: uuid.UUID
    discovery_event_id: uuid.UUID | None
    topic: str | None
    title: str
    message: str
    priority: str
    is_read: bool
    read_at: datetime | None
    created_at: datetime


def _get_or_create_preferences(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> UserPreference:
    pref = db.scalar(
        select(UserPreference).where(
            UserPreference.workspace_id == workspace_id,
            UserPreference.user_id == user_id,
        )
    )
    if pref is not None:
        return pref
    pref = UserPreference(
        workspace_id=workspace_id,
        user_id=user_id,
        preferred_categories=[],
        muted_categories=[],
        muted_sources=[],
        min_importance_score=0.0,
        digest_frequency="daily",
        alerts_enabled=True,
    )
    db.add(pref)
    db.commit()
    db.refresh(pref)
    return pref


def _serialize_preferences(pref: UserPreference) -> UserPreferenceResponse:
    digest = pref.digest_frequency
    if digest not in {"realtime", "daily", "weekly", "off"}:
        digest = "daily"
    return UserPreferenceResponse(
        id=pref.id,
        workspace_id=pref.workspace_id,
        user_id=pref.user_id,
        preferred_categories=list(pref.preferred_categories or []),
        muted_categories=list(pref.muted_categories or []),
        muted_sources=list(pref.muted_sources or []),
        min_importance_score=float(pref.min_importance_score or 0.0),
        digest_frequency=digest,  # type: ignore[arg-type]
        alerts_enabled=bool(pref.alerts_enabled),
        updated_at=pref.updated_at,
    )


def _upsert_interaction(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    discovery_id: uuid.UUID,
    interaction_type: Literal["saved", "dismissed"],
) -> DiscoveryInteraction:
    existing = db.scalar(
        select(DiscoveryInteraction).where(
            DiscoveryInteraction.workspace_id == workspace_id,
            DiscoveryInteraction.user_id == user_id,
            DiscoveryInteraction.discovery_event_id == discovery_id,
        )
    )
    if existing is None:
        existing = DiscoveryInteraction(
            workspace_id=workspace_id,
            user_id=user_id,
            discovery_event_id=discovery_id,
            interaction_type=interaction_type,
        )
        db.add(existing)
    else:
        existing.interaction_type = interaction_type
    return existing


@router.get("/preferences", response_model=UserPreferenceResponse)
def get_user_preferences_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> UserPreferenceResponse:
    """Return discovery personalization preferences for the current user and workspace."""
    pref = _get_or_create_preferences(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
    )
    return _serialize_preferences(pref)


@router.put("/preferences", response_model=UserPreferenceResponse)
def update_user_preferences_endpoint(
    payload: UserPreferencePayload,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> UserPreferenceResponse:
    """Update discovery personalization preferences for the current user and workspace."""
    pref = _get_or_create_preferences(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
    )
    pref.preferred_categories = [c.strip() for c in payload.preferred_categories if c.strip()]
    pref.muted_categories = [c.strip() for c in payload.muted_categories if c.strip()]
    pref.muted_sources = [s.strip() for s in payload.muted_sources if s.strip()]
    pref.min_importance_score = float(payload.min_importance_score)
    pref.digest_frequency = payload.digest_frequency
    pref.alerts_enabled = payload.alerts_enabled
    db.commit()
    db.refresh(pref)
    return _serialize_preferences(pref)


@router.get("/topics", response_model=list[UserTopicResponse])
def list_user_topics_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[UserTopicResponse]:
    """List followed personalization topics for the current user in the active workspace."""
    rows = list(
        db.scalars(
            select(UserTopic)
            .where(
                UserTopic.workspace_id == context.workspace_id,
                UserTopic.user_id == context.user_id,
                UserTopic.is_active.is_(True),
            )
            .order_by(UserTopic.created_at.desc())
        ).all()
    )
    return [
        UserTopicResponse(
            id=row.id,
            topic=row.topic,
            weight=float(row.weight),
            is_active=bool(row.is_active),
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post(
    "/topics",
    response_model=UserTopicResponse,
    status_code=status.HTTP_201_CREATED,
)
def follow_user_topic_endpoint(
    payload: UserTopicRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> UserTopicResponse:
    """Follow a topic with an optional relevance weight."""
    clean_topic = payload.topic.strip()
    if not clean_topic:
        raise BadRequestError("Topic must not be blank")

    row = db.scalar(
        select(UserTopic).where(
            UserTopic.workspace_id == context.workspace_id,
            UserTopic.user_id == context.user_id,
            UserTopic.topic == clean_topic,
        )
    )
    if row is None:
        row = UserTopic(
            workspace_id=context.workspace_id,
            user_id=context.user_id,
            topic=clean_topic,
            weight=float(payload.weight),
            is_active=True,
        )
        db.add(row)
    else:
        row.weight = float(payload.weight)
        row.is_active = True

    # Keep TopicFollow in sync for legacy /api/v1/discoveries/topics/followed callers
    follow = db.scalar(
        select(TopicFollow).where(
            TopicFollow.workspace_id == context.workspace_id,
            TopicFollow.user_id == context.user_id,
            TopicFollow.topic == clean_topic,
        )
    )
    if follow is None:
        db.add(
            TopicFollow(
                workspace_id=context.workspace_id,
                user_id=context.user_id,
                topic=clean_topic,
            )
        )

    db.commit()
    db.refresh(row)
    return UserTopicResponse(
        id=row.id,
        topic=row.topic,
        weight=float(row.weight),
        is_active=bool(row.is_active),
        created_at=row.created_at,
    )


@router.delete("/topics/{topic}")
def unfollow_user_topic_endpoint(
    topic: str,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, bool]:
    """Unfollow a personalization topic."""
    clean_topic = topic.strip()
    row = db.scalar(
        select(UserTopic).where(
            UserTopic.workspace_id == context.workspace_id,
            UserTopic.user_id == context.user_id,
            UserTopic.topic == clean_topic,
        )
    )
    if row is not None:
        db.delete(row)

    follow = db.scalar(
        select(TopicFollow).where(
            TopicFollow.workspace_id == context.workspace_id,
            TopicFollow.user_id == context.user_id,
            TopicFollow.topic == clean_topic,
        )
    )
    if follow is not None:
        db.delete(follow)

    db.commit()
    return {"removed": row is not None or follow is not None}


@router.get("/saved", response_model=list[SavedDiscoveryItem])
def list_saved_discoveries_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[SavedDiscoveryItem]:
    """List discoveries explicitly saved by the current user in the active workspace."""
    saved_rows = list(
        db.scalars(
            select(SavedDiscovery)
            .where(
                SavedDiscovery.workspace_id == context.workspace_id,
                SavedDiscovery.user_id == context.user_id,
            )
            .order_by(SavedDiscovery.created_at.desc())
        ).all()
    )
    if not saved_rows:
        return []

    event_ids = [row.discovery_event_id for row in saved_rows]
    events_by_id = {
        ev.id: ev
        for ev in db.scalars(
            select(DiscoveryEvent).where(
                DiscoveryEvent.workspace_id == context.workspace_id,
                DiscoveryEvent.id.in_(event_ids),
            )
        ).all()
    }
    results: list[SavedDiscoveryItem] = []
    for row in saved_rows:
        ev = events_by_id.get(row.discovery_event_id)
        if ev is None:
            continue
        _ = ev.attributions
        results.append(
            SavedDiscoveryItem(
                id=row.id,
                discovery_event_id=row.discovery_event_id,
                note=row.note,
                tags=list(row.tags or []),
                created_at=row.created_at,
                discovery=serialize_discovery_card(ev, user_interaction="saved"),
            )
        )
    return results


@router.post("/events/{discovery_id}/save", response_model=DiscoveryInteractionResponse)
def save_discovery_personalization_endpoint(
    discovery_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    payload: SaveDiscoveryRequest | None = None,
) -> DiscoveryInteractionResponse:
    """Save a discovery event with optional note/tags and record saved interaction."""
    get_workspace_discovery_or_404(
        db,
        workspace_id=context.workspace_id,
        discovery_id=discovery_id,
    )
    saved = db.scalar(
        select(SavedDiscovery).where(
            SavedDiscovery.workspace_id == context.workspace_id,
            SavedDiscovery.user_id == context.user_id,
            SavedDiscovery.discovery_event_id == discovery_id,
        )
    )
    clean_tags = [t.strip() for t in (payload.tags if payload else []) if t.strip()]
    if saved is None:
        saved = SavedDiscovery(
            workspace_id=context.workspace_id,
            user_id=context.user_id,
            discovery_event_id=discovery_id,
            note=payload.note if payload else None,
            tags=clean_tags,
        )
        db.add(saved)
    elif payload is not None:
        if payload.note is not None:
            saved.note = payload.note
        if payload.tags:
            saved.tags = clean_tags

    interaction = _upsert_interaction(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        discovery_id=discovery_id,
        interaction_type="saved",
    )
    db.commit()
    db.refresh(interaction)
    return DiscoveryInteractionResponse(
        id=interaction.id,
        discovery_event_id=discovery_id,
        interaction_type="saved",
        created_at=interaction.created_at,
        updated_at=interaction.updated_at,
    )


@router.delete("/events/{discovery_id}/save")
def unsave_discovery_personalization_endpoint(
    discovery_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, bool]:
    """Remove a saved discovery bookmark and its saved interaction."""
    saved = db.scalar(
        select(SavedDiscovery).where(
            SavedDiscovery.workspace_id == context.workspace_id,
            SavedDiscovery.user_id == context.user_id,
            SavedDiscovery.discovery_event_id == discovery_id,
        )
    )
    interaction = db.scalar(
        select(DiscoveryInteraction).where(
            DiscoveryInteraction.workspace_id == context.workspace_id,
            DiscoveryInteraction.user_id == context.user_id,
            DiscoveryInteraction.discovery_event_id == discovery_id,
            DiscoveryInteraction.interaction_type == "saved",
        )
    )
    removed = saved is not None or interaction is not None
    if saved is not None:
        db.delete(saved)
    if interaction is not None:
        db.delete(interaction)
    db.commit()
    return {"removed": removed}


@router.post("/events/{discovery_id}/dismiss", response_model=DiscoveryInteractionResponse)
def dismiss_discovery_personalization_endpoint(
    discovery_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> DiscoveryInteractionResponse:
    """Dismiss a discovery event and remove it from saved bookmarks if present."""
    get_workspace_discovery_or_404(
        db,
        workspace_id=context.workspace_id,
        discovery_id=discovery_id,
    )
    saved = db.scalar(
        select(SavedDiscovery).where(
            SavedDiscovery.workspace_id == context.workspace_id,
            SavedDiscovery.user_id == context.user_id,
            SavedDiscovery.discovery_event_id == discovery_id,
        )
    )
    if saved is not None:
        db.delete(saved)

    interaction = _upsert_interaction(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        discovery_id=discovery_id,
        interaction_type="dismissed",
    )
    db.commit()
    db.refresh(interaction)
    return DiscoveryInteractionResponse(
        id=interaction.id,
        discovery_event_id=discovery_id,
        interaction_type="dismissed",
        created_at=interaction.created_at,
        updated_at=interaction.updated_at,
    )


def _load_user_preference_filters(
    db: Session, *, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[set[str], set[str], set[str], float]:
    pref = db.scalar(
        select(UserPreference).where(
            UserPreference.workspace_id == workspace_id,
            UserPreference.user_id == user_id,
        )
    )
    if pref is None:
        return set(), set(), set(), 0.0
    preferred_cats = {c.lower() for c in pref.preferred_categories}
    muted_cats = {c.lower() for c in pref.muted_categories}
    muted_sources = {s.lower() for s in pref.muted_sources}
    return preferred_cats, muted_cats, muted_sources, float(pref.min_importance_score)


def _load_topic_weights(
    db: Session, *, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> dict[str, float]:
    user_topics = db.scalars(
        select(UserTopic).where(
            UserTopic.workspace_id == workspace_id,
            UserTopic.user_id == user_id,
            UserTopic.is_active.is_(True),
        )
    ).all()
    topic_weights: dict[str, float] = {t.topic.lower(): float(t.weight) for t in user_topics}
    legacy_follows = db.scalars(
        select(TopicFollow).where(
            TopicFollow.workspace_id == workspace_id,
            TopicFollow.user_id == user_id,
        )
    ).all()
    for legacy_follow in legacy_follows:
        topic_weights.setdefault(legacy_follow.topic.lower(), 1.0)
    return topic_weights


def _load_interaction_and_saved_ids(
    db: Session, *, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[dict[uuid.UUID, str], set[uuid.UUID]]:
    interactions = db.scalars(
        select(DiscoveryInteraction).where(
            DiscoveryInteraction.workspace_id == workspace_id,
            DiscoveryInteraction.user_id == user_id,
        )
    ).all()
    interaction_map: dict[uuid.UUID, str] = {
        row.discovery_event_id: row.interaction_type for row in interactions
    }
    saved_ids: set[uuid.UUID] = {
        row.discovery_event_id
        for row in db.scalars(
            select(SavedDiscovery).where(
                SavedDiscovery.workspace_id == workspace_id,
                SavedDiscovery.user_id == user_id,
            )
        ).all()
    }
    for event_id, itype in interaction_map.items():
        if itype == "saved":
            saved_ids.add(event_id)
    return interaction_map, saved_ids


def _collect_saved_affinity(
    events: list[DiscoveryEvent], saved_ids: set[uuid.UUID]
) -> tuple[set[str], set[str]]:
    saved_categories: set[str] = set()
    saved_entities: set[str] = set()
    for ev in events:
        if ev.id not in saved_ids:
            continue
        if ev.primary_category:
            saved_categories.add(ev.primary_category.lower())
        saved_categories.update(c.lower() for c in (ev.categories or []))
        saved_entities.update(e.lower() for e in (ev.entities or []))
    return saved_categories, saved_entities


def _event_category_set(ev: DiscoveryEvent) -> set[str]:
    ev_cats = {c.lower() for c in (ev.categories or [])}
    if ev.primary_category:
        ev_cats.add(ev.primary_category.lower())
    return ev_cats


def _is_recommendation_eligible(
    ev: DiscoveryEvent,
    *,
    interaction_map: dict[uuid.UUID, str],
    ev_cats: set[str],
    muted_cats: set[str],
    muted_sources: set[str],
    min_importance: float,
) -> bool:
    if interaction_map.get(ev.id) == "dismissed":
        return False
    if muted_cats and (ev_cats & muted_cats):
        return False
    if float(ev.importance_score or 0.0) < min_importance:
        return False
    _ = ev.attributions
    if muted_sources and ev.attributions:
        publishers = {a.publisher.lower() for a in ev.attributions if a.publisher}
        if publishers and publishers.issubset(muted_sources):
            return False
    return True


def _score_recommendation_event(
    ev: DiscoveryEvent,
    *,
    ev_cats: set[str],
    topic_weights: dict[str, float],
    preferred_cats: set[str],
    saved_categories: set[str],
    saved_entities: set[str],
    saved_ids: set[uuid.UUID],
) -> tuple[float, DiscoveryCardSummary]:
    importance = float(ev.importance_score or 0.0)
    trending = float(ev.trending_score or 0.0)
    score = 0.45 * importance + 0.25 * trending
    reasons: list[str] = []

    searchable = " ".join(
        [ev.title or "", ev.summary or "", *(ev.categories or []), *(ev.entities or [])]
    ).lower()
    for topic_lower, weight in topic_weights.items():
        if topic_lower in searchable:
            score += 0.25 * weight
            reasons.append(f"Matches followed topic: {topic_lower}")

    if preferred_cats and (ev_cats & preferred_cats):
        score += 0.2
        reasons.append("Matches preferred category")

    is_saved = ev.id in saved_ids
    if saved_categories and (ev_cats & saved_categories) and not is_saved:
        score += 0.15
        reasons.append("Similar to saved discoveries")

    ev_entities = {e.lower() for e in (ev.entities or [])}
    if saved_entities and (ev_entities & saved_entities) and not is_saved:
        score += 0.15
        reasons.append("Shares entities with saved discoveries")

    if not reasons:
        reasons.append("High importance and trending momentum")

    card = serialize_discovery_card(
        ev,
        user_interaction="saved" if is_saved else None,
        recommendation_score=round(min(score, 1.0), 4),
        recommendation_reasons=reasons[:3],
    )
    return score, card


def _build_applied_rules(
    *,
    topic_weights: dict[str, float],
    preferred_cats: set[str],
    muted_cats: set[str],
    muted_sources: set[str],
    min_importance: float,
    saved_ids: set[uuid.UUID],
) -> list[str]:
    applied_rules = [
        "exclude_dismissed",
        "importance_and_trending_baseline",
    ]
    if topic_weights:
        applied_rules.append("followed_topic_boost")
    if preferred_cats or muted_cats or muted_sources or min_importance > 0:
        applied_rules.append("user_preference_filters")
    if saved_ids:
        applied_rules.append("saved_affinity_boost")
    return applied_rules


@router.get("/recommendations", response_model=RecommendationFeedResponse)
def get_rule_based_recommendations_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> RecommendationFeedResponse:
    """Return rule-based personalized discovery recommendations for the active user."""
    preferred_cats, muted_cats, muted_sources, min_importance = _load_user_preference_filters(
        db, workspace_id=context.workspace_id, user_id=context.user_id
    )
    topic_weights = _load_topic_weights(
        db, workspace_id=context.workspace_id, user_id=context.user_id
    )
    interaction_map, saved_ids = _load_interaction_and_saved_ids(
        db, workspace_id=context.workspace_id, user_id=context.user_id
    )
    events = list(
        db.scalars(
            select(DiscoveryEvent).where(DiscoveryEvent.workspace_id == context.workspace_id)
        ).all()
    )
    saved_categories, saved_entities = _collect_saved_affinity(events, saved_ids)

    scored: list[tuple[float, DiscoveryCardSummary]] = []
    for ev in events:
        ev_cats = _event_category_set(ev)
        if not _is_recommendation_eligible(
            ev,
            interaction_map=interaction_map,
            ev_cats=ev_cats,
            muted_cats=muted_cats,
            muted_sources=muted_sources,
            min_importance=min_importance,
        ):
            continue
        scored.append(
            _score_recommendation_event(
                ev,
                ev_cats=ev_cats,
                topic_weights=topic_weights,
                preferred_cats=preferred_cats,
                saved_categories=saved_categories,
                saved_entities=saved_entities,
                saved_ids=saved_ids,
            )
        )

    scored.sort(key=lambda pair: pair[0], reverse=True)
    applied_rules = _build_applied_rules(
        topic_weights=topic_weights,
        preferred_cats=preferred_cats,
        muted_cats=muted_cats,
        muted_sources=muted_sources,
        min_importance=min_importance,
        saved_ids=saved_ids,
    )
    return RecommendationFeedResponse(
        items=[card for _, card in scored[:limit]],
        total_count=len(scored),
        applied_rules=applied_rules,
    )


@router.get("/alerts", response_model=list[DiscoveryAlertResponse])
def list_discovery_alerts_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    unread_only: Annotated[bool, Query()] = False,
) -> list[DiscoveryAlertResponse]:
    """List personalized discovery alerts for the current user and workspace."""
    stmt = select(DiscoveryAlert).where(
        DiscoveryAlert.workspace_id == context.workspace_id,
        DiscoveryAlert.user_id == context.user_id,
    )
    if unread_only:
        stmt = stmt.where(DiscoveryAlert.is_read.is_(False))
    rows = list(db.scalars(stmt.order_by(DiscoveryAlert.created_at.desc())).all())
    return [
        DiscoveryAlertResponse(
            id=row.id,
            discovery_event_id=row.discovery_event_id,
            topic=row.topic,
            title=row.title,
            message=row.message,
            priority=row.priority,
            is_read=bool(row.is_read),
            read_at=row.read_at,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post("/alerts/{alert_id}/read", response_model=DiscoveryAlertResponse)
def mark_discovery_alert_read_endpoint(
    alert_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> DiscoveryAlertResponse:
    """Mark a discovery alert as read."""
    row = db.scalar(
        select(DiscoveryAlert).where(
            DiscoveryAlert.id == alert_id,
            DiscoveryAlert.workspace_id == context.workspace_id,
            DiscoveryAlert.user_id == context.user_id,
        )
    )
    if row is None:
        raise NotFoundError("Discovery alert not found", details={"alert_id": str(alert_id)})
    row.is_read = True
    row.read_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)
    return DiscoveryAlertResponse(
        id=row.id,
        discovery_event_id=row.discovery_event_id,
        topic=row.topic,
        title=row.title,
        message=row.message,
        priority=row.priority,
        is_read=bool(row.is_read),
        read_at=row.read_at,
        created_at=row.created_at,
    )
