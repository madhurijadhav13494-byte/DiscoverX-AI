from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.discoveries.agent import run_discovery_agent_for_event
from app.modules.discoveries.models import AgentRun, DiscoveryEventHistory, TopicFollow
from app.modules.discoveries.schemas import (
    AgentRunSummary,
    DiscoveryCardSummary,
    DiscoveryDetailResponse,
    DiscoveryEventHistoryItem,
    DiscoveryFeedResponse,
    TopicFollowSummary,
)
from app.modules.sources.models import DiscoveryEvent, EventAttribution
from app.modules.sources.schemas import EventAttributionSummary

SortMode = Literal["latest", "trending", "important"]


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _encode_cursor(offset: int) -> str:
    payload = json.dumps({"offset": offset}).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii")


def _decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii"))
        data = json.loads(raw.decode("utf-8"))
        offset = int(data.get("offset", 0))
        return max(0, offset)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid pagination cursor",
        ) from exc


def serialize_discovery_card(event: DiscoveryEvent) -> DiscoveryCardSummary:
    """Convert a DiscoveryEvent and its attributions into a DiscoveryCardSummary."""
    attrs = list(event.attributions or [])
    primary = next((a for a in attrs if a.match_type == "primary"), attrs[0] if attrs else None)
    serialized_attrs = [
        EventAttributionSummary(
            id=a.id,
            article_id=a.article_id,
            source_id=a.source_id,
            source_url=a.source_url,
            publisher=a.publisher,
            published_at=a.published_at,
            source_identity=a.source_identity,
            verification_status=a.verification_status,
            match_type=a.match_type,
            match_score=a.match_score,
        )
        for a in attrs
    ]
    return DiscoveryCardSummary(
        id=event.id,
        title=event.title,
        summary=event.summary,
        primary_category=event.primary_category,
        categories=list(event.categories or []),
        entities=list(event.entities or []),
        importance_score=float(event.importance_score or 0.0),
        trending_score=float(event.trending_score or 0.0),
        content_opportunity_score=float(event.content_opportunity_score or 0.0),
        score_breakdown=dict(event.score_breakdown or {}),
        classified_at=event.classified_at,
        earliest_published_at=event.earliest_published_at,
        latest_published_at=event.latest_published_at,
        source_count=event.source_count,
        article_count=event.article_count,
        source_url=primary.source_url if primary else None,
        publisher=primary.publisher if primary else None,
        published_at=primary.published_at if primary else event.earliest_published_at,
        source_identity=primary.source_identity if primary else None,
        verification_status=primary.verification_status if primary else None,
        attributions=serialized_attrs,
    )


def _event_matches_topic(event: DiscoveryEvent, topic: str) -> bool:
    needle = topic.strip().lower()
    if not needle:
        return True
    if needle == (event.primary_category or "").lower():
        return True
    if any(needle in c.lower() for c in (event.categories or [])):
        return True
    if any(needle in e.lower() for e in (event.entities or [])):
        return True
    haystack = f"{event.title} {event.summary}".lower()
    return needle in haystack


def _event_matches_source(
    event: DiscoveryEvent, source_id: uuid.UUID | None, source: str | None
) -> bool:
    attrs: list[EventAttribution] = list(event.attributions or [])
    if source_id is not None and not any(a.source_id == source_id for a in attrs):
        return False
    if source:
        needle = source.strip().lower()
        if not any(
            needle in (a.source_identity or "").lower() or needle in (a.publisher or "").lower()
            for a in attrs
        ):
            return False
    return True


def _sort_key(event: DiscoveryEvent, sort: SortMode) -> tuple[float, float]:
    created_ts = (_ensure_utc(event.created_at) or datetime.min.replace(tzinfo=UTC)).timestamp()
    pub_dt = _ensure_utc(event.latest_published_at or event.earliest_published_at)
    latest_ts = pub_dt.timestamp() if pub_dt is not None else created_ts
    if sort == "trending":
        return (float(event.trending_score or 0.0), latest_ts)
    if sort == "important":
        return (float(event.importance_score or 0.0), latest_ts)
    return (latest_ts, created_ts)


def list_discoveries_feed(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    cursor: str | None = None,
    limit: int = 20,
    category: str | None = None,
    source_id: uuid.UUID | None = None,
    source: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    min_importance: float | None = None,
    followed_topic: str | None = None,
    followed_only: bool = False,
    sort: SortMode = "latest",
) -> DiscoveryFeedResponse:
    """Query, filter, sort, and cursor-paginate discovery events for a workspace."""
    offset = _decode_cursor(cursor)

    stmt = select(DiscoveryEvent).where(DiscoveryEvent.workspace_id == workspace_id)
    if min_importance is not None:
        stmt = stmt.where(DiscoveryEvent.importance_score >= min_importance)

    events = list(db.scalars(stmt).all())
    for ev in events:
        _ = ev.attributions

    followed_topics: list[str] = []
    if followed_only:
        followed_topics = [
            tf.topic
            for tf in db.scalars(
                select(TopicFollow).where(
                    TopicFollow.workspace_id == workspace_id,
                    TopicFollow.user_id == user_id,
                )
            ).all()
        ]

    from_utc = _ensure_utc(date_from)
    to_utc = _ensure_utc(date_to)

    filtered: list[DiscoveryEvent] = []
    for ev in events:
        if category:
            cat_lower = category.strip().lower()
            cats = [c.lower() for c in (ev.categories or [])]
            if (ev.primary_category or "").lower() != cat_lower and cat_lower not in cats:
                continue

        if not _event_matches_source(ev, source_id, source):
            continue

        ev_date = _ensure_utc(ev.latest_published_at or ev.earliest_published_at or ev.created_at)
        if from_utc is not None and ev_date is not None and ev_date < from_utc:
            continue
        if to_utc is not None and ev_date is not None and ev_date > to_utc:
            continue

        if followed_topic and not _event_matches_topic(ev, followed_topic):
            continue

        if followed_only:
            if not followed_topics or not any(
                _event_matches_topic(ev, topic) for topic in followed_topics
            ):
                continue

        filtered.append(ev)

    filtered.sort(key=lambda e: _sort_key(e, sort), reverse=True)

    total_count = len(filtered)
    page_items = filtered[offset : offset + limit]
    has_more = (offset + limit) < total_count
    next_cursor = _encode_cursor(offset + limit) if has_more else None

    return DiscoveryFeedResponse(
        items=[serialize_discovery_card(ev) for ev in page_items],
        next_cursor=next_cursor,
        has_more=has_more,
        total_count=total_count,
    )


def get_workspace_discovery_or_404(
    db: Session, *, workspace_id: uuid.UUID, discovery_id: uuid.UUID
) -> DiscoveryEvent:
    """Fetch a discovery event in the active workspace or raise HTTP 404."""
    event = db.scalar(
        select(DiscoveryEvent).where(
            DiscoveryEvent.id == discovery_id,
            DiscoveryEvent.workspace_id == workspace_id,
        )
    )
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Discovery event not found",
        )
    _ = event.attributions
    return event


def get_discovery_detail(
    db: Session, *, workspace_id: uuid.UUID, discovery_id: uuid.UUID
) -> DiscoveryDetailResponse:
    """Return full discovery detail with source links, related announcements, and history."""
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

    scored_related: list[tuple[int, float, DiscoveryEvent]] = []
    for cand in candidates:
        cand_cats = {c.lower() for c in (cand.categories or [])}
        if cand.primary_category:
            cand_cats.add(cand.primary_category.lower())
        cand_ents = {e.lower() for e in (cand.entities or [])}
        overlap = len(event_ents & cand_ents) * 2 + len(event_cats & cand_cats)
        if overlap > 0:
            _ = cand.attributions
            scored_related.append((overlap, float(cand.importance_score or 0.0), cand))

    scored_related.sort(key=lambda item: (item[0], item[1]), reverse=True)
    related = [serialize_discovery_card(item[2]) for item in scored_related[:5]]

    history_rows = list(
        db.scalars(
            select(DiscoveryEventHistory)
            .where(
                DiscoveryEventHistory.workspace_id == workspace_id,
                DiscoveryEventHistory.discovery_event_id == event.id,
            )
            .order_by(
                DiscoveryEventHistory.occurred_at.asc(),
                DiscoveryEventHistory.created_at.asc(),
            )
        ).all()
    )

    latest_run = db.scalar(
        select(AgentRun)
        .where(
            AgentRun.workspace_id == workspace_id,
            AgentRun.discovery_event_id == event.id,
        )
        .order_by(AgentRun.started_at.desc())
    )

    return DiscoveryDetailResponse(
        discovery=serialize_discovery_card(event),
        related_announcements=related,
        event_history=[DiscoveryEventHistoryItem.model_validate(h) for h in history_rows],
        latest_agent_run=AgentRunSummary.model_validate(latest_run) if latest_run else None,
    )


def analyze_discovery_event(
    db: Session, *, workspace_id: uuid.UUID, discovery_id: uuid.UUID
) -> DiscoveryDetailResponse:
    """Run the Discovery Agent on a specific event and return updated detail."""
    event = get_workspace_discovery_or_404(db, workspace_id=workspace_id, discovery_id=discovery_id)
    run_discovery_agent_for_event(db, event=event, record_history=True)
    db.commit()
    return get_discovery_detail(db, workspace_id=workspace_id, discovery_id=discovery_id)


def list_followed_topics(
    db: Session, *, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> list[TopicFollowSummary]:
    """List topics followed by the user in the active workspace."""
    rows = list(
        db.scalars(
            select(TopicFollow)
            .where(
                TopicFollow.workspace_id == workspace_id,
                TopicFollow.user_id == user_id,
            )
            .order_by(TopicFollow.created_at.desc())
        ).all()
    )
    return [TopicFollowSummary.model_validate(r) for r in rows]


def follow_topic(
    db: Session, *, workspace_id: uuid.UUID, user_id: uuid.UUID, topic: str
) -> TopicFollowSummary:
    """Follow a discovery topic for the user in the active workspace."""
    normalized = topic.strip()
    if not normalized:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Topic must not be empty",
        )
    existing = db.scalar(
        select(TopicFollow).where(
            TopicFollow.workspace_id == workspace_id,
            TopicFollow.user_id == user_id,
            TopicFollow.topic == normalized,
        )
    )
    if existing is not None:
        return TopicFollowSummary.model_validate(existing)

    follow = TopicFollow(
        workspace_id=workspace_id,
        user_id=user_id,
        topic=normalized,
    )
    db.add(follow)
    db.commit()
    db.refresh(follow)
    return TopicFollowSummary.model_validate(follow)


def unfollow_topic(
    db: Session, *, workspace_id: uuid.UUID, user_id: uuid.UUID, topic: str
) -> dict[str, bool]:
    """Unfollow a discovery topic for the user in the active workspace."""
    normalized = topic.strip()
    existing = db.scalar(
        select(TopicFollow).where(
            TopicFollow.workspace_id == workspace_id,
            TopicFollow.user_id == user_id,
            TopicFollow.topic == normalized,
        )
    )
    if existing is not None:
        db.delete(existing)
        db.commit()
    return {"unfollowed": True}
