from __future__ import annotations

import logging
import math
import uuid
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.discoveries.models import DiscoveryEventHistory
from app.modules.discovery.models import EventSource
from app.modules.sources.models import (
    EMBEDDING_DIMENSIONS,
    DiscoveryEvent,
    EventAttribution,
    NormalizedArticle,
    Source,
)
from app.modules.sources.normalization import (
    classify_discovery,
    cosine_similarity,
    extract_entities,
)
from app.modules.sources.normalization import (
    compute_text_embedding as _fallback_text_embedding,
)

logger = logging.getLogger(__name__)

DEFAULT_SIMILARITY_THRESHOLD = 0.80


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _normalize_vector(vec: list[float], dimensions: int = EMBEDDING_DIMENSIONS) -> list[float]:
    """Project or pad a vector to the configured dimensions and unit-normalize it."""
    if not vec:
        out = [0.0] * dimensions
        out[0] = 1.0
        return out
    if len(vec) >= dimensions:
        sliced = [float(v) for v in vec[:dimensions]]
    else:
        sliced = [float(v) for v in vec] + [0.0] * (dimensions - len(vec))
    norm = math.sqrt(sum(v * v for v in sliced))
    if norm == 0.0:
        sliced[0] = 1.0
        return sliced
    return [round(v / norm, 6) for v in sliced]


@lru_cache(maxsize=2)
def _load_sentence_transformer(model_name: str) -> Any | None:
    """Lazily load SentenceTransformer when installed; return None if unavailable."""
    try:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(model_name)
    except Exception:
        logger.debug("sentence_transformers_unavailable", extra={"model_name": model_name})
        return None


def compute_text_embedding(
    text_input: str,
    *,
    model_name: str | None = None,
    use_sentence_transformers: bool | None = None,
) -> list[float]:
    """Compute a normalized embedding using Sentence Transformers with deterministic fallback."""
    settings = get_settings()
    use_st = (
        settings.embedding_use_sentence_transformers
        if use_sentence_transformers is None
        else use_sentence_transformers
    )
    resolved_model = model_name or settings.embedding_model_name

    if use_st:
        model = _load_sentence_transformer(resolved_model)
        if model is not None:
            encoded = model.encode(text_input, normalize_embeddings=True)
            raw_list = encoded.tolist() if hasattr(encoded, "tolist") else list(encoded)
            return _normalize_vector([float(v) for v in raw_list])

    return _fallback_text_embedding(text_input, "")


def pgvector_semantic_similarity(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    query_embedding: list[float],
    threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    limit: int = 10,
) -> list[tuple[DiscoveryEvent, float]]:
    """Find semantically similar DiscoveryEvents using pgvector on PostgreSQL or cosine fallback."""
    if not query_embedding:
        return []

    dialect_name = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect_name == "postgresql":
        vec_literal = "[" + ",".join(f"{float(v):.6f}" for v in query_embedding) + "]"
        try:
            rows = db.execute(
                text(
                    """
                    SELECT id, (1.0 - (embedding <=> CAST(:vec AS vector))) AS similarity
                    FROM discovery_events
                    WHERE workspace_id = :workspace_id
                      AND embedding IS NOT NULL
                    ORDER BY embedding <=> CAST(:vec AS vector) ASC
                    LIMIT :limit
                    """
                ),
                {"vec": vec_literal, "workspace_id": workspace_id, "limit": limit},
            ).all()
            matched: list[tuple[DiscoveryEvent, float]] = []
            for row in rows:
                sim = float(row.similarity)
                if sim < threshold:
                    continue
                event = db.scalar(select(DiscoveryEvent).where(DiscoveryEvent.id == row.id))
                if event is not None:
                    matched.append((event, round(sim, 4)))
            return matched
        except Exception:
            logger.debug("pgvector_query_fallback_to_python", exc_info=True)

    candidates = db.scalars(
        select(DiscoveryEvent).where(
            DiscoveryEvent.workspace_id == workspace_id,
            DiscoveryEvent.embedding.is_not(None),
        )
    ).all()
    scored: list[tuple[DiscoveryEvent, float]] = []
    for event in candidates:
        if not event.embedding:
            continue
        sim = cosine_similarity(query_embedding, list(event.embedding))
        if sim >= threshold:
            scored.append((event, round(sim, 4)))
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:limit]


def _find_existing_event_for_article(db: Session, article_id: uuid.UUID) -> DiscoveryEvent | None:
    existing_attr = db.scalar(
        select(EventAttribution).where(EventAttribution.article_id == article_id)
    )
    if existing_attr is None:
        return None
    return db.scalar(
        select(DiscoveryEvent).where(DiscoveryEvent.id == existing_attr.discovery_event_id)
    )


def _find_duplicate_target_event(db: Session, duplicate_of_id: uuid.UUID) -> DiscoveryEvent | None:
    primary_attr = db.scalar(
        select(EventAttribution).where(EventAttribution.article_id == duplicate_of_id)
    )
    if primary_attr is not None:
        target_event = db.scalar(
            select(DiscoveryEvent).where(DiscoveryEvent.id == primary_attr.discovery_event_id)
        )
        if target_event is not None:
            return target_event
    return db.scalar(
        select(DiscoveryEvent).where(DiscoveryEvent.primary_article_id == duplicate_of_id)
    )


def _resolve_target_event(
    db: Session,
    *,
    article: NormalizedArticle,
    article_embedding: list[float],
    similarity_threshold: float,
) -> tuple[DiscoveryEvent | None, str, float]:
    match_type = article.duplicate_match_type or "primary"
    match_score = article.duplicate_score if article.duplicate_score is not None else 1.0

    if article.is_duplicate and article.duplicate_of_id is not None:
        target_event = _find_duplicate_target_event(db, article.duplicate_of_id)
        if target_event is not None:
            return target_event, match_type, match_score

    similar = pgvector_semantic_similarity(
        db,
        workspace_id=article.workspace_id,
        query_embedding=article_embedding,
        threshold=similarity_threshold,
        limit=1,
    )
    if similar:
        target_event, sim_score = similar[0]
        return target_event, "semantic", sim_score

    return None, match_type, match_score


def _create_discovery_event(
    db: Session,
    *,
    article: NormalizedArticle,
    article_embedding: list[float],
) -> DiscoveryEvent:
    categories = classify_discovery(article.title, article.content_text)
    entities = extract_entities(article.title, article.content_text)
    target_event = DiscoveryEvent(
        workspace_id=article.workspace_id,
        primary_article_id=article.duplicate_of_id or article.id,
        title=article.title,
        summary=article.content_text[:600] if article.content_text else "",
        categories=categories,
        primary_category=categories[0] if categories else "AI",
        entities=entities,
        earliest_published_at=article.published_at,
        latest_published_at=article.published_at,
        source_count=1,
        article_count=1,
        embedding=article_embedding,
    )
    db.add(target_event)
    db.flush()
    return target_event


def _record_event_attribution_and_source(
    db: Session,
    *,
    target_event: DiscoveryEvent,
    article: NormalizedArticle,
    source: Source,
    match_type: str,
    match_score: float,
) -> None:
    db.add(
        EventAttribution(
            workspace_id=article.workspace_id,
            discovery_event_id=target_event.id,
            article_id=article.id,
            source_id=source.id,
            source_url=article.canonical_url,
            publisher=article.publisher,
            published_at=article.published_at,
            source_identity=source.source_identity,
            verification_status=source.verification_status,
            match_type=match_type,
            match_score=match_score,
        )
    )
    existing_event_source = db.scalar(
        select(EventSource).where(
            EventSource.discovery_event_id == target_event.id,
            EventSource.article_id == article.id,
        )
    )
    if existing_event_source is None:
        db.add(
            EventSource(
                discovery_event_id=target_event.id,
                source_id=source.id,
                article_id=article.id,
                source_url=article.canonical_url,
                publisher=article.publisher,
                published_at=article.published_at,
                match_type=match_type,
                match_score=match_score,
            )
        )
    db.flush()


def _merge_unique_tags(existing: list[str] | None, additions: list[str]) -> list[str]:
    merged = list(existing or [])
    for tag in additions:
        if tag not in merged:
            merged.append(tag)
    return merged


def _refresh_event_metadata(
    db: Session, *, target_event: DiscoveryEvent, article: NormalizedArticle
) -> None:
    attrs = db.scalars(
        select(EventAttribution).where(EventAttribution.discovery_event_id == target_event.id)
    ).all()
    target_event.article_count = len(attrs)
    target_event.source_count = len({a.source_id for a in attrs})
    pub_dates = [_ensure_utc(a.published_at) for a in attrs if a.published_at is not None]
    target_event.earliest_published_at = min(pub_dates) if pub_dates else None
    target_event.latest_published_at = max(pub_dates) if pub_dates else None
    target_event.categories = _merge_unique_tags(
        target_event.categories, classify_discovery(article.title, article.content_text)
    )
    target_event.entities = _merge_unique_tags(
        target_event.entities, extract_entities(article.title, article.content_text)
    )
    db.add(target_event)
    db.flush()


def cluster_article_into_event(
    db: Session,
    *,
    article: NormalizedArticle,
    source: Source,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
) -> DiscoveryEvent:
    """Cluster an article into a DiscoveryEvent with per-source attribution."""
    existing_event = _find_existing_event_for_article(db, article.id)
    if existing_event is not None:
        return existing_event

    article_embedding = (
        list(article.embedding)
        if article.embedding
        else compute_text_embedding(f"{article.title}\n{article.content_text}")
    )

    target_event, match_type, match_score = _resolve_target_event(
        db,
        article=article,
        article_embedding=article_embedding,
        similarity_threshold=similarity_threshold,
    )

    created_new = target_event is None
    if target_event is None:
        target_event = _create_discovery_event(
            db, article=article, article_embedding=article_embedding
        )

    _record_event_attribution_and_source(
        db,
        target_event=target_event,
        article=article,
        source=source,
        match_type=match_type,
        match_score=match_score,
    )
    _refresh_event_metadata(db, target_event=target_event, article=article)

    publisher_label = article.publisher or source.name
    summary = (
        f"Created discovery event from {publisher_label}"
        if created_new
        else f"Clustered {match_type} attribution from {publisher_label}"
    )
    db.add(
        DiscoveryEventHistory(
            workspace_id=target_event.workspace_id,
            discovery_event_id=target_event.id,
            event_type="event_created" if created_new else "attribution_added",
            actor="clustering_engine",
            summary=summary,
            metadata_json={
                "source_id": str(source.id),
                "article_id": str(article.id),
                "match_type": match_type,
                "match_score": match_score,
            },
            occurred_at=datetime.now(UTC),
        )
    )
    db.commit()
    db.refresh(target_event)
    return target_event
