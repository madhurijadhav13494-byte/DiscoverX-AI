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
from app.modules.discoveries.models import (
    AgentRun,
    DiscoveryEventHistory,
    DiscoveryInteraction,
    TopicFollow,
)
from app.modules.discoveries.schemas import (
    DISCOVERY_CATEGORIES,
    AgentRunSummary,
    DiscoveryCardSummary,
    DiscoveryDetailResponse,
    DiscoveryEventHistoryItem,
    DiscoveryFeedResponse,
    DiscoveryInteractionResponse,
    DiscoverySearchResponse,
    SearchSuggestionItem,
    SearchSuggestionsResponse,
    TopicFollowSummary,
)
from app.modules.sources.models import DiscoveryEvent, EventAttribution
from app.modules.sources.schemas import EventAttributionSummary

SortMode = Literal["latest", "trending", "important", "recommended"]
InteractionType = Literal["saved", "dismissed"]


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


def serialize_discovery_card(
    event: DiscoveryEvent,
    *,
    user_interaction: InteractionType | None = None,
    recommendation_score: float | None = None,
    recommendation_reasons: list[str] | None = None,
) -> DiscoveryCardSummary:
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
        user_interaction=user_interaction,
        recommendation_score=recommendation_score,
        recommendation_reasons=list(recommendation_reasons or []),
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


def _load_user_interactions_map(
    db: Session, *, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> dict[uuid.UUID, InteractionType]:
    rows = db.scalars(
        select(DiscoveryInteraction).where(
            DiscoveryInteraction.workspace_id == workspace_id,
            DiscoveryInteraction.user_id == user_id,
        )
    ).all()
    result: dict[uuid.UUID, InteractionType] = {}
    for row in rows:
        if row.interaction_type in ("saved", "dismissed"):
            result[row.discovery_event_id] = row.interaction_type  # type: ignore[assignment]
    return result


def _build_preference_signals(
    events: list[DiscoveryEvent],
    interactions: dict[uuid.UUID, InteractionType],
    followed_topics: list[str],
) -> tuple[set[str], set[str], set[str], set[str], list[str]]:
    saved_cats: set[str] = set()
    saved_ents: set[str] = set()
    dismissed_cats: set[str] = set()
    dismissed_ents: set[str] = set()

    for ev in events:
        itype = interactions.get(ev.id)
        if not itype:
            continue
        cats = {c.lower() for c in (ev.categories or []) if c}
        if ev.primary_category:
            cats.add(ev.primary_category.lower())
        ents = {e.lower() for e in (ev.entities or []) if e}
        if itype == "saved":
            saved_cats.update(cats)
            saved_ents.update(ents)
        elif itype == "dismissed":
            dismissed_cats.update(cats)
            dismissed_ents.update(ents)

    # Saved signals take precedence over dismissed signals for shared tags
    dismissed_cats -= saved_cats
    dismissed_ents -= saved_ents
    return saved_cats, saved_ents, dismissed_cats, dismissed_ents, followed_topics


def _compute_base_personalized_score(event: DiscoveryEvent) -> float:
    return (
        0.45 * float(event.importance_score or 0.0)
        + 0.35 * float(event.trending_score or 0.0)
        + 0.20 * float(event.content_opportunity_score or 0.0)
    )


def _event_category_and_entity_sets(event: DiscoveryEvent) -> tuple[set[str], set[str]]:
    ev_cats = {c.lower() for c in (event.categories or []) if c}
    if event.primary_category:
        ev_cats.add(event.primary_category.lower())
    ev_ents = {e.lower() for e in (event.entities or []) if e}
    return ev_cats, ev_ents


def _compute_positive_boosts(
    event: DiscoveryEvent,
    *,
    interaction: InteractionType | None,
    ev_cats: set[str],
    ev_ents: set[str],
    saved_cats: set[str],
    saved_ents: set[str],
    followed_topics: list[str],
) -> tuple[float, list[str]]:
    boost = 0.0
    reasons: list[str] = []

    matched_topics = [t for t in followed_topics if _event_matches_topic(event, t)]
    if matched_topics:
        boost += 0.25
        reasons.append(f"Followed topic: {matched_topics[0]}")

    if ev_ents & saved_ents:
        boost += 0.25
        sample_ent = next((e for e in (event.entities or []) if e.lower() in saved_ents), "topic")
        reasons.append(f"Matches saved entity: {sample_ent}")
    elif ev_cats & saved_cats:
        boost += 0.20
        reasons.append(f"Matches saved category: {event.primary_category}")

    if interaction == "saved":
        boost += 0.10
        reasons.append("Saved by you")

    return boost, reasons


def _compute_negative_penalties(
    *,
    interaction: InteractionType | None,
    ev_cats: set[str],
    ev_ents: set[str],
    dismissed_cats: set[str],
    dismissed_ents: set[str],
) -> float:
    penalty = 0.0
    if ev_ents & dismissed_ents:
        penalty -= 0.25
    elif ev_cats & dismissed_cats:
        penalty -= 0.20
    if interaction == "dismissed":
        penalty -= 0.50
    return penalty


def _score_personalized_event(
    event: DiscoveryEvent,
    *,
    interaction: InteractionType | None,
    saved_cats: set[str],
    saved_ents: set[str],
    dismissed_cats: set[str],
    dismissed_ents: set[str],
    followed_topics: list[str],
) -> tuple[float, list[str]]:
    """Rule-based personalized ranking score with explainable reasons."""
    base = _compute_base_personalized_score(event)
    ev_cats, ev_ents = _event_category_and_entity_sets(event)
    boost, reasons = _compute_positive_boosts(
        event,
        interaction=interaction,
        ev_cats=ev_cats,
        ev_ents=ev_ents,
        saved_cats=saved_cats,
        saved_ents=saved_ents,
        followed_topics=followed_topics,
    )
    penalty = _compute_negative_penalties(
        interaction=interaction,
        ev_cats=ev_cats,
        ev_ents=ev_ents,
        dismissed_cats=dismissed_cats,
        dismissed_ents=dismissed_ents,
    )
    if not reasons:
        reasons.append("High importance and trending score")

    score = round(max(0.0, min(1.0, base + boost + penalty)), 4)
    return score, reasons


def _sort_key(
    event: DiscoveryEvent,
    sort: SortMode,
    personalized_scores: dict[uuid.UUID, tuple[float, list[str]]] | None = None,
) -> tuple[float, float]:
    created_ts = (_ensure_utc(event.created_at) or datetime.min.replace(tzinfo=UTC)).timestamp()
    pub_dt = _ensure_utc(event.latest_published_at or event.earliest_published_at)
    latest_ts = pub_dt.timestamp() if pub_dt is not None else created_ts
    if sort == "recommended" and personalized_scores is not None:
        rec_score = personalized_scores.get(event.id, (0.0, []))[0]
        return (rec_score, latest_ts)
    if sort == "trending":
        return (float(event.trending_score or 0.0), latest_ts)
    if sort == "important":
        return (float(event.importance_score or 0.0), latest_ts)
    return (latest_ts, created_ts)


def _load_followed_topics(db: Session, *, workspace_id: uuid.UUID, user_id: uuid.UUID) -> list[str]:
    return [
        tf.topic
        for tf in db.scalars(
            select(TopicFollow).where(
                TopicFollow.workspace_id == workspace_id,
                TopicFollow.user_id == user_id,
            )
        ).all()
    ]


def _event_matches_category(ev: DiscoveryEvent, category: str | None) -> bool:
    if not category:
        return True
    cat_lower = category.strip().lower()
    cats = [c.lower() for c in (ev.categories or [])]
    return (ev.primary_category or "").lower() == cat_lower or cat_lower in cats


def _event_matches_date_range(
    ev: DiscoveryEvent, from_utc: datetime | None, to_utc: datetime | None
) -> bool:
    ev_date = _ensure_utc(ev.latest_published_at or ev.earliest_published_at or ev.created_at)
    if ev_date is None:
        return True
    if from_utc is not None and ev_date < from_utc:
        return False
    if to_utc is not None and ev_date > to_utc:
        return False
    return True


def _event_matches_follow_filters(
    ev: DiscoveryEvent,
    *,
    followed_topic: str | None,
    followed_only: bool,
    followed_topics: list[str],
) -> bool:
    if followed_topic and not _event_matches_topic(ev, followed_topic):
        return False
    if not followed_only:
        return True
    return bool(followed_topics) and any(_event_matches_topic(ev, t) for t in followed_topics)


def _event_matches_feed_filters(
    ev: DiscoveryEvent,
    *,
    itype: InteractionType | None,
    category: str | None,
    source_id: uuid.UUID | None,
    source: str | None,
    from_utc: datetime | None,
    to_utc: datetime | None,
    followed_topic: str | None,
    followed_only: bool,
    followed_topics: list[str],
    saved_only: bool,
    include_dismissed: bool,
) -> bool:
    if saved_only and itype != "saved":
        return False
    if not include_dismissed and itype == "dismissed":
        return False
    if not _event_matches_category(ev, category):
        return False
    if not _event_matches_source(ev, source_id, source):
        return False
    if not _event_matches_date_range(ev, from_utc, to_utc):
        return False
    return _event_matches_follow_filters(
        ev,
        followed_topic=followed_topic,
        followed_only=followed_only,
        followed_topics=followed_topics,
    )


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
    saved_only: bool = False,
    include_dismissed: bool = False,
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

    interactions = _load_user_interactions_map(db, workspace_id=workspace_id, user_id=user_id)
    followed_topics = _load_followed_topics(db, workspace_id=workspace_id, user_id=user_id)

    saved_cats, saved_ents, dismissed_cats, dismissed_ents, _ = _build_preference_signals(
        events, interactions, followed_topics
    )
    personalized_scores: dict[uuid.UUID, tuple[float, list[str]]] = {
        ev.id: _score_personalized_event(
            ev,
            interaction=interactions.get(ev.id),
            saved_cats=saved_cats,
            saved_ents=saved_ents,
            dismissed_cats=dismissed_cats,
            dismissed_ents=dismissed_ents,
            followed_topics=followed_topics,
        )
        for ev in events
    }

    from_utc = _ensure_utc(date_from)
    to_utc = _ensure_utc(date_to)
    filtered = [
        ev
        for ev in events
        if _event_matches_feed_filters(
            ev,
            itype=interactions.get(ev.id),
            category=category,
            source_id=source_id,
            source=source,
            from_utc=from_utc,
            to_utc=to_utc,
            followed_topic=followed_topic,
            followed_only=followed_only,
            followed_topics=followed_topics,
            saved_only=saved_only,
            include_dismissed=include_dismissed,
        )
    ]

    filtered.sort(key=lambda e: _sort_key(e, sort, personalized_scores), reverse=True)

    total_count = len(filtered)
    page_items = filtered[offset : offset + limit]
    has_more = (offset + limit) < total_count
    next_cursor = _encode_cursor(offset + limit) if has_more else None

    return DiscoveryFeedResponse(
        items=[
            serialize_discovery_card(
                ev,
                user_interaction=interactions.get(ev.id),
                recommendation_score=personalized_scores[ev.id][0],
                recommendation_reasons=personalized_scores[ev.id][1],
            )
            for ev in page_items
        ],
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


def record_discovery_interaction(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    discovery_id: uuid.UUID,
    interaction_type: InteractionType,
) -> DiscoveryInteractionResponse:
    """Record or update a user's save/dismiss interaction for a discovery event."""
    get_workspace_discovery_or_404(db, workspace_id=workspace_id, discovery_id=discovery_id)
    existing = db.scalar(
        select(DiscoveryInteraction).where(
            DiscoveryInteraction.workspace_id == workspace_id,
            DiscoveryInteraction.user_id == user_id,
            DiscoveryInteraction.discovery_event_id == discovery_id,
        )
    )
    if existing is not None:
        existing.interaction_type = interaction_type
        db.commit()
        db.refresh(existing)
        return DiscoveryInteractionResponse.model_validate(existing)

    interaction = DiscoveryInteraction(
        workspace_id=workspace_id,
        user_id=user_id,
        discovery_event_id=discovery_id,
        interaction_type=interaction_type,
    )
    db.add(interaction)
    db.commit()
    db.refresh(interaction)
    return DiscoveryInteractionResponse.model_validate(interaction)


def get_search_suggestions(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    query: str,
    limit: int = 8,
) -> SearchSuggestionsResponse:
    """Return autocomplete suggestions across categories, followed topics, entities, and titles."""
    cleaned = query.strip()
    needle = cleaned.lower()

    events = list(
        db.scalars(select(DiscoveryEvent).where(DiscoveryEvent.workspace_id == workspace_id)).all()
    )
    interactions = _load_user_interactions_map(db, workspace_id=workspace_id, user_id=user_id)
    followed_topics = [
        tf.topic
        for tf in db.scalars(
            select(TopicFollow).where(
                TopicFollow.workspace_id == workspace_id,
                TopicFollow.user_id == user_id,
            )
        ).all()
    ]

    candidates: list[tuple[int, SearchSuggestionItem]] = []
    seen: set[tuple[str, str]] = set()

    def _add(
        text: str,
        kind: Literal["topic", "entity", "category", "discovery"],
        discovery_id: uuid.UUID | None = None,
    ) -> None:
        val = text.strip()
        if not val:
            return
        lower_val = val.lower()
        key = (lower_val, kind)
        if key in seen:
            return
        if needle:
            if lower_val.startswith(needle):
                rank = 0
            elif needle in lower_val:
                rank = 1
            else:
                return
        else:
            rank = 2
        seen.add(key)
        candidates.append(
            (rank, SearchSuggestionItem(text=val, kind=kind, discovery_id=discovery_id))
        )

    for topic in followed_topics:
        _add(topic, "topic")
    for cat in DISCOVERY_CATEGORIES:
        _add(cat, "category")
    for ev in events:
        if interactions.get(ev.id) == "dismissed":
            continue
        for ent in ev.entities or []:
            _add(ent, "entity")
        _add(ev.title, "discovery", ev.id)

    kind_priority = {"topic": 0, "entity": 1, "category": 2, "discovery": 3}
    candidates.sort(
        key=lambda item: (item[0], kind_priority.get(item[1].kind, 9), item[1].text.lower())
    )
    return SearchSuggestionsResponse(
        query=cleaned,
        suggestions=[item[1] for item in candidates[:limit]],
    )


def _build_event_search_haystack(ev: DiscoveryEvent) -> tuple[str, str, str, str]:
    title_l = (ev.title or "").lower()
    summary_l = (ev.summary or "").lower()
    cats_l = " ".join([ev.primary_category or "", *(ev.categories or [])]).lower()
    ents_l = " ".join(ev.entities or []).lower()
    pubs_l = " ".join(
        f"{a.publisher or ''} {a.source_identity or ''}" for a in (ev.attributions or [])
    ).lower()
    full_haystack = f"{title_l} {summary_l} {cats_l} {ents_l} {pubs_l}"
    return title_l, cats_l, ents_l, full_haystack


def _compute_search_relevance(
    cleaned: str, tokens: list[str], title_l: str, cats_l: str, ents_l: str
) -> int:
    if not cleaned:
        return 0
    relevance = 0
    q_lower = cleaned.lower()
    if q_lower in title_l:
        relevance += 4
    if q_lower in ents_l or q_lower in cats_l:
        relevance += 3
    for tok in tokens:
        if tok in title_l:
            relevance += 2
        elif tok in ents_l or tok in cats_l:
            relevance += 1
    return relevance


def _score_search_candidate(
    ev: DiscoveryEvent,
    *,
    cleaned: str,
    tokens: list[str],
    category: str | None,
    include_dismissed: bool,
    itype: InteractionType | None,
    saved_cats: set[str],
    saved_ents: set[str],
    dismissed_cats: set[str],
    dismissed_ents: set[str],
    followed_topics: list[str],
) -> tuple[int, float, DiscoveryEvent, float, list[str]] | None:
    if not include_dismissed and itype == "dismissed":
        return None
    if not _event_matches_category(ev, category):
        return None

    title_l, cats_l, ents_l, full_haystack = _build_event_search_haystack(ev)
    if tokens and not all(tok in full_haystack for tok in tokens):
        return None

    relevance = _compute_search_relevance(cleaned, tokens, title_l, cats_l, ents_l)
    rec_score, rec_reasons = _score_personalized_event(
        ev,
        interaction=itype,
        saved_cats=saved_cats,
        saved_ents=saved_ents,
        dismissed_cats=dismissed_cats,
        dismissed_ents=dismissed_ents,
        followed_topics=followed_topics,
    )
    return (relevance, rec_score, ev, rec_score, rec_reasons)


def search_discoveries(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    query: str,
    cursor: str | None = None,
    limit: int = 20,
    category: str | None = None,
    include_dismissed: bool = False,
) -> DiscoverySearchResponse:
    """Search discovery events across title, summary, categories, entities, and sources."""
    offset = _decode_cursor(cursor)
    cleaned = query.strip()
    tokens = [tok.lower() for tok in cleaned.split() if tok.strip()]

    events = list(
        db.scalars(select(DiscoveryEvent).where(DiscoveryEvent.workspace_id == workspace_id)).all()
    )
    for ev in events:
        _ = ev.attributions

    interactions = _load_user_interactions_map(db, workspace_id=workspace_id, user_id=user_id)
    followed_topics = _load_followed_topics(db, workspace_id=workspace_id, user_id=user_id)
    saved_cats, saved_ents, dismissed_cats, dismissed_ents, _ = _build_preference_signals(
        events, interactions, followed_topics
    )

    scored_matches: list[tuple[int, float, DiscoveryEvent, float, list[str]]] = []
    for ev in events:
        candidate = _score_search_candidate(
            ev,
            cleaned=cleaned,
            tokens=tokens,
            category=category,
            include_dismissed=include_dismissed,
            itype=interactions.get(ev.id),
            saved_cats=saved_cats,
            saved_ents=saved_ents,
            dismissed_cats=dismissed_cats,
            dismissed_ents=dismissed_ents,
            followed_topics=followed_topics,
        )
        if candidate is not None:
            scored_matches.append(candidate)

    scored_matches.sort(key=lambda item: (item[0], item[1]), reverse=True)
    total_count = len(scored_matches)
    page = scored_matches[offset : offset + limit]
    has_more = (offset + limit) < total_count
    next_cursor = _encode_cursor(offset + limit) if has_more else None

    return DiscoverySearchResponse(
        query=cleaned,
        items=[
            serialize_discovery_card(
                item[2],
                user_interaction=interactions.get(item[2].id),
                recommendation_score=item[3],
                recommendation_reasons=item[4],
            )
            for item in page
        ],
        next_cursor=next_cursor,
        has_more=has_more,
        total_count=total_count,
    )
