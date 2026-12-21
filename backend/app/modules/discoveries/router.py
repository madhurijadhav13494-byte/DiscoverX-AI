from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.discoveries.schemas import (
    DISCOVERY_CATEGORIES,
    DiscoveryDetailResponse,
    DiscoveryFeedResponse,
    DiscoveryInteractionResponse,
    DiscoverySearchResponse,
    FollowTopicRequest,
    SearchSuggestionsResponse,
    TopicFollowSummary,
)
from app.modules.discoveries.service import (
    analyze_discovery_event,
    follow_topic,
    get_discovery_detail,
    get_search_suggestions,
    list_discoveries_feed,
    list_followed_topics,
    record_discovery_interaction,
    search_discoveries,
    unfollow_topic,
)
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext

router = APIRouter(prefix="/api/v1/discoveries", tags=["discoveries"])
search_router = APIRouter(prefix="/api/v1/search", tags=["search"])


@router.get("/categories", response_model=list[str])
def list_discovery_categories_endpoint() -> list[str]:
    """Return the twelve canonical DiscoveryX AI categories."""
    return list(DISCOVERY_CATEGORIES)


@router.get("/topics/followed", response_model=list[TopicFollowSummary])
def list_followed_topics_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TopicFollowSummary]:
    """List topics followed by the authenticated user in the active workspace."""
    return list_followed_topics(db, workspace_id=context.workspace_id, user_id=context.user_id)


@router.post(
    "/topics/followed",
    response_model=TopicFollowSummary,
    status_code=status.HTTP_201_CREATED,
)
def follow_topic_endpoint(
    payload: FollowTopicRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> TopicFollowSummary:
    """Follow a discovery topic for personalized feed filtering."""
    return follow_topic(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        topic=payload.topic,
    )


@router.delete("/topics/followed/{topic}")
def unfollow_topic_endpoint(
    topic: str,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, bool]:
    """Unfollow a discovery topic."""
    return unfollow_topic(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        topic=topic,
    )


@router.get("", response_model=DiscoveryFeedResponse)
def list_discoveries_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    category: Annotated[str | None, Query()] = None,
    source_id: Annotated[uuid.UUID | None, Query()] = None,
    source: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    min_importance: Annotated[float | None, Query(ge=0.0, le=1.0)] = None,
    followed_topic: Annotated[str | None, Query()] = None,
    followed_only: Annotated[bool, Query()] = False,
    saved_only: Annotated[bool, Query()] = False,
    include_dismissed: Annotated[bool, Query()] = False,
    sort: Annotated[Literal["latest", "trending", "important", "recommended"], Query()] = "latest",
) -> DiscoveryFeedResponse:
    """List discovery cards with filters and cursor pagination."""
    return list_discoveries_feed(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        cursor=cursor,
        limit=limit,
        category=category,
        source_id=source_id,
        source=source,
        date_from=date_from,
        date_to=date_to,
        min_importance=min_importance,
        followed_topic=followed_topic,
        followed_only=followed_only,
        saved_only=saved_only,
        include_dismissed=include_dismissed,
        sort=sort,
    )


@router.get("/latest", response_model=DiscoveryFeedResponse)
def list_latest_discoveries_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    category: Annotated[str | None, Query()] = None,
    source_id: Annotated[uuid.UUID | None, Query()] = None,
    source: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    min_importance: Annotated[float | None, Query(ge=0.0, le=1.0)] = None,
    followed_topic: Annotated[str | None, Query()] = None,
    followed_only: Annotated[bool, Query()] = False,
) -> DiscoveryFeedResponse:
    """List latest discovery cards with cursor pagination."""
    return list_discoveries_feed(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        cursor=cursor,
        limit=limit,
        category=category,
        source_id=source_id,
        source=source,
        date_from=date_from,
        date_to=date_to,
        min_importance=min_importance,
        followed_topic=followed_topic,
        followed_only=followed_only,
        sort="latest",
    )


@router.get("/trending", response_model=DiscoveryFeedResponse)
def list_trending_discoveries_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    category: Annotated[str | None, Query()] = None,
    source_id: Annotated[uuid.UUID | None, Query()] = None,
    source: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    min_importance: Annotated[float | None, Query(ge=0.0, le=1.0)] = None,
    followed_topic: Annotated[str | None, Query()] = None,
    followed_only: Annotated[bool, Query()] = False,
) -> DiscoveryFeedResponse:
    """List trending discovery cards ranked by trending_score with cursor pagination."""
    return list_discoveries_feed(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        cursor=cursor,
        limit=limit,
        category=category,
        source_id=source_id,
        source=source,
        date_from=date_from,
        date_to=date_to,
        min_importance=min_importance,
        followed_topic=followed_topic,
        followed_only=followed_only,
        sort="trending",
    )


@router.get("/important", response_model=DiscoveryFeedResponse)
def list_important_discoveries_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    category: Annotated[str | None, Query()] = None,
    source_id: Annotated[uuid.UUID | None, Query()] = None,
    source: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    min_importance: Annotated[float | None, Query(ge=0.0, le=1.0)] = None,
    followed_topic: Annotated[str | None, Query()] = None,
    followed_only: Annotated[bool, Query()] = False,
) -> DiscoveryFeedResponse:
    """List important discovery cards ranked by importance_score with cursor pagination."""
    return list_discoveries_feed(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        cursor=cursor,
        limit=limit,
        category=category,
        source_id=source_id,
        source=source,
        date_from=date_from,
        date_to=date_to,
        min_importance=min_importance,
        followed_topic=followed_topic,
        followed_only=followed_only,
        sort="important",
    )


@router.get("/recommended", response_model=DiscoveryFeedResponse)
def list_recommended_discoveries_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    category: Annotated[str | None, Query()] = None,
    source_id: Annotated[uuid.UUID | None, Query()] = None,
    source: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    min_importance: Annotated[float | None, Query(ge=0.0, le=1.0)] = None,
    followed_topic: Annotated[str | None, Query()] = None,
    followed_only: Annotated[bool, Query()] = False,
) -> DiscoveryFeedResponse:
    """List personalized discovery recommendations ranked by user interactions and topics."""
    return list_discoveries_feed(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        cursor=cursor,
        limit=limit,
        category=category,
        source_id=source_id,
        source=source,
        date_from=date_from,
        date_to=date_to,
        min_importance=min_importance,
        followed_topic=followed_topic,
        followed_only=followed_only,
        sort="recommended",
    )


@router.get("/{discovery_id}", response_model=DiscoveryDetailResponse)
def get_discovery_detail_endpoint(
    discovery_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> DiscoveryDetailResponse:
    """Return full discovery detail with source links, related announcements, and history."""
    return get_discovery_detail(db, workspace_id=context.workspace_id, discovery_id=discovery_id)


@router.post("/{discovery_id}/analyze", response_model=DiscoveryDetailResponse)
def analyze_discovery_endpoint(
    discovery_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> DiscoveryDetailResponse:
    """Run the Discovery Agent on a discovery event and return updated detail."""
    return analyze_discovery_event(db, workspace_id=context.workspace_id, discovery_id=discovery_id)


@router.post("/{discovery_id}/save", response_model=DiscoveryInteractionResponse)
def save_discovery_endpoint(
    discovery_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> DiscoveryInteractionResponse:
    """Save a discovery event to improve future personalized recommendations."""
    return record_discovery_interaction(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        discovery_id=discovery_id,
        interaction_type="saved",
    )


@router.post("/{discovery_id}/dismiss", response_model=DiscoveryInteractionResponse)
def dismiss_discovery_endpoint(
    discovery_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> DiscoveryInteractionResponse:
    """Dismiss a discovery event to suppress it and tune future recommendations."""
    return record_discovery_interaction(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        discovery_id=discovery_id,
        interaction_type="dismissed",
    )


@search_router.get("/suggestions", response_model=SearchSuggestionsResponse)
def search_suggestions_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str, Query(max_length=200)] = "",
    limit: Annotated[int, Query(ge=1, le=20)] = 8,
) -> SearchSuggestionsResponse:
    """Return autocomplete suggestions for a partial discovery search query."""
    return get_search_suggestions(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        query=q,
        limit=limit,
    )


@search_router.get("", response_model=DiscoverySearchResponse)
def search_discoveries_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str, Query(max_length=200)] = "",
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    category: Annotated[str | None, Query()] = None,
    include_dismissed: Annotated[bool, Query()] = False,
) -> DiscoverySearchResponse:
    """Search discovery events by query string with personalization-aware ranking."""
    return search_discoveries(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        query=q,
        cursor=cursor,
        limit=limit,
        category=category,
        include_dismissed=include_dismissed,
    )
