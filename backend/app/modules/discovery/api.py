from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.discoveries.schemas import (
    DiscoveryCardSummary,
    DiscoveryDetailResponse,
    DiscoveryFeedResponse,
)
from app.modules.discoveries.service import (
    get_discovery_detail,
    get_workspace_discovery_or_404,
    list_discoveries_feed,
    serialize_discovery_card,
)
from app.modules.discovery.models import EventSource
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext
from app.modules.sources.models import DiscoveryEvent, Source
from app.modules.sources.schemas import EventAttributionSummary

router = APIRouter(prefix="/api/v1/discoveries", tags=["discovery"])


def list_discovery_sources(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    discovery_id: uuid.UUID,
) -> list[EventAttributionSummary]:
    """Return attributed source links for a discovery event in the active workspace."""
    event = get_workspace_discovery_or_404(db, workspace_id=workspace_id, discovery_id=discovery_id)
    results: list[EventAttributionSummary] = []
    seen_article_ids: set[uuid.UUID] = set()

    for attr in event.attributions or []:
        seen_article_ids.add(attr.article_id)
        results.append(
            EventAttributionSummary(
                id=attr.id,
                article_id=attr.article_id,
                source_id=attr.source_id,
                source_url=attr.source_url,
                publisher=attr.publisher,
                published_at=attr.published_at,
                source_identity=attr.source_identity,
                verification_status=attr.verification_status,
                match_type=attr.match_type,
                match_score=float(attr.match_score),
            )
        )

    event_sources = list(
        db.scalars(select(EventSource).where(EventSource.discovery_event_id == event.id)).all()
    )
    if event_sources:
        source_ids = {es.source_id for es in event_sources}
        sources_by_id = {
            src.id: src for src in db.scalars(select(Source).where(Source.id.in_(source_ids))).all()
        }
        for es in event_sources:
            if es.article_id in seen_article_ids:
                continue
            seen_article_ids.add(es.article_id)
            src = sources_by_id.get(es.source_id)
            results.append(
                EventAttributionSummary(
                    id=es.id,
                    article_id=es.article_id,
                    source_id=es.source_id,
                    source_url=es.source_url,
                    publisher=es.publisher,
                    published_at=es.published_at,
                    source_identity=src.source_identity if src else "custom_rss",
                    verification_status=src.verification_status if src else "unverified",
                    match_type=es.match_type,
                    match_score=float(es.match_score),
                )
            )

    results.sort(key=lambda item: (item.match_type != "primary", -item.match_score))
    return results


def list_related_discoveries(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    discovery_id: uuid.UUID,
    limit: int = 5,
) -> list[DiscoveryCardSummary]:
    """Return related discovery cards ranked by entity and category overlap."""
    event = get_workspace_discovery_or_404(db, workspace_id=workspace_id, discovery_id=discovery_id)
    candidates = list(
        db.scalars(
            select(DiscoveryEvent).where(
                DiscoveryEvent.workspace_id == workspace_id,
                DiscoveryEvent.id != event.id,
            )
        ).all()
    )

    event_cats = {c.lower() for c in (event.categories or [])}
    if event.primary_category:
        event_cats.add(event.primary_category.lower())
    event_ents = {e.lower() for e in (event.entities or [])}

    scored: list[tuple[int, float, DiscoveryEvent]] = []
    for cand in candidates:
        cand_cats = {c.lower() for c in (cand.categories or [])}
        if cand.primary_category:
            cand_cats.add(cand.primary_category.lower())
        cand_ents = {e.lower() for e in (cand.entities or [])}
        overlap = len(event_ents & cand_ents) * 2 + len(event_cats & cand_cats)
        if overlap > 0:
            _ = cand.attributions
            scored.append((overlap, float(cand.importance_score or 0.0), cand))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [serialize_discovery_card(item[2]) for item in scored[:limit]]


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


@router.get("/{discovery_id}", response_model=DiscoveryDetailResponse)
def get_discovery_detail_endpoint(
    discovery_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> DiscoveryDetailResponse:
    """Return full discovery detail with source links, related announcements, and history."""
    return get_discovery_detail(db, workspace_id=context.workspace_id, discovery_id=discovery_id)


@router.get("/{discovery_id}/sources", response_model=list[EventAttributionSummary])
def list_discovery_sources_endpoint(
    discovery_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[EventAttributionSummary]:
    """Return attributed sources for a specific discovery event."""
    return list_discovery_sources(db, workspace_id=context.workspace_id, discovery_id=discovery_id)


@router.get("/{discovery_id}/related", response_model=list[DiscoveryCardSummary])
def list_related_discoveries_endpoint(
    discovery_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
) -> list[DiscoveryCardSummary]:
    """Return related discovery announcements for a specific discovery event."""
    return list_related_discoveries(
        db,
        workspace_id=context.workspace_id,
        discovery_id=discovery_id,
        limit=limit,
    )
