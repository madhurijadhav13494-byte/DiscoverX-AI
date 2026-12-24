from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, BadRequestError, ConflictError, NotFoundError
from app.modules.identity.models import Workspace
from app.modules.sources.models import (
    DiscoveryEvent,
    EventAttribution,
    IngestionRun,
    NormalizedArticle,
    RawPayload,
    Source,
)
from app.modules.sources.normalization import (
    canonicalize_url,
    classify_discovery,
    compute_content_hash,
    compute_text_embedding,
    cosine_similarity,
    extract_entities,
    infer_source_identity,
    parse_source_payload,
    sha256_hex,
)
from app.modules.sources.schemas import (
    CreateSourceRequest,
    DiscoveryEventSummary,
    EventAttributionSummary,
    IngestionRunSummary,
    NormalizedArticleSummary,
    SourceHealthResponse,
    SourceSummary,
    SourceTestResponse,
    UpdateSourceRequest,
)

PLAN_SOURCE_LIMITS: dict[str, int] = {
    "free": 5,
    "pro": 50,
    "enterprise": 500,
}

SEMANTIC_SIMILARITY_THRESHOLD = 0.75


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def compute_window_idempotency_key(
    source_id: uuid.UUID,
    poll_interval_seconds: int,
    at: datetime | None = None,
) -> str:
    """Compute a deterministic idempotency key for the current polling window."""
    now = at or _utcnow()
    interval = max(60, poll_interval_seconds)
    bucket = int(now.timestamp()) // interval
    return f"poll:{source_id}:{bucket}"


def serialize_source(source: Source) -> SourceSummary:
    """Convert a Source ORM model into a SourceSummary schema."""
    return SourceSummary(
        id=source.id,
        workspace_id=source.workspace_id,
        name=source.name,
        connector_type=source.connector_type,
        endpoint_url=source.endpoint_url,
        poll_interval_seconds=source.poll_interval_seconds,
        poll_schedule=source.poll_schedule,
        is_active=source.is_active,
        config_json=dict(source.config_json or {}),
        last_polled_at=source.last_polled_at,
        next_poll_at=source.next_poll_at,
        last_test_status=source.last_test_status,
        last_test_at=source.last_test_at,
        last_error=source.last_error,
        source_identity=source.source_identity,
        verification_status=source.verification_status,
        health_status=source.health_status if source.is_active else "paused",
        consecutive_failures=source.consecutive_failures,
        total_failures=source.total_failures,
        last_success_at=source.last_success_at,
        last_failure_at=source.last_failure_at,
        retry_count=source.retry_count,
        max_retries=source.max_retries,
        next_retry_at=source.next_retry_at,
        created_at=source.created_at,
        updated_at=source.updated_at,
    )


def serialize_run(run: IngestionRun) -> IngestionRunSummary:
    """Convert an IngestionRun ORM model into an IngestionRunSummary schema."""
    return IngestionRunSummary(
        id=run.id,
        workspace_id=run.workspace_id,
        source_id=run.source_id,
        idempotency_key=run.idempotency_key,
        status=run.status,
        fetched_count=run.fetched_count,
        new_count=run.new_count,
        duplicate_count=run.duplicate_count,
        retry_count=run.retry_count,
        retry_of_run_id=run.retry_of_run_id,
        outcome=run.outcome,
        error_message=run.error_message,
        started_at=run.started_at,
        completed_at=run.completed_at,
    )


def serialize_discovery_event(event: DiscoveryEvent) -> DiscoveryEventSummary:
    """Convert a DiscoveryEvent ORM model into a DiscoveryEventSummary schema."""
    attributions = [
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
            match_score=attr.match_score,
        )
        for attr in event.attributions
    ]
    return DiscoveryEventSummary(
        id=event.id,
        workspace_id=event.workspace_id,
        primary_article_id=event.primary_article_id,
        title=event.title,
        summary=event.summary,
        categories=list(event.categories or []),
        entities=list(event.entities or []),
        earliest_published_at=event.earliest_published_at,
        latest_published_at=event.latest_published_at,
        source_count=event.source_count,
        article_count=event.article_count,
        attributions=attributions,
        created_at=event.created_at,
        updated_at=event.updated_at,
    )


def serialize_article(article: NormalizedArticle) -> NormalizedArticleSummary:
    """Convert a NormalizedArticle ORM model into a NormalizedArticleSummary schema."""
    return NormalizedArticleSummary(
        id=article.id,
        workspace_id=article.workspace_id,
        source_id=article.source_id,
        raw_payload_id=article.raw_payload_id,
        canonical_url=article.canonical_url,
        title=article.title,
        content_text=article.content_text,
        publisher=article.publisher,
        author=article.author,
        published_at=article.published_at,
        is_duplicate=article.is_duplicate,
        duplicate_of_id=article.duplicate_of_id,
        duplicate_match_type=article.duplicate_match_type,
        duplicate_score=article.duplicate_score,
        created_at=article.created_at,
    )


def get_workspace_source_or_404(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
) -> Source:
    """Fetch an active (non-deleted) source scoped to the workspace or raise NotFoundError."""
    source = db.scalar(
        select(Source).where(
            Source.id == source_id,
            Source.workspace_id == workspace_id,
            Source.deleted_at.is_(None),
        )
    )
    if source is None:
        raise NotFoundError("Source not found")
    return source


def create_source(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: CreateSourceRequest,
) -> Source:
    """Create a new source in the workspace while enforcing plan source quotas."""
    workspace = db.scalar(select(Workspace).where(Workspace.id == workspace_id))
    plan = workspace.subscription_plan if workspace else "free"
    limit = PLAN_SOURCE_LIMITS.get(plan, PLAN_SOURCE_LIMITS["free"])

    current_count = db.scalar(
        select(func.count(Source.id)).where(
            Source.workspace_id == workspace_id,
            Source.deleted_at.is_(None),
        )
    )
    if (current_count or 0) >= limit:
        raise AppError(
            f"Workspace plan '{plan}' allows at most {limit} sources",
            code="SOURCE_QUOTA_EXCEEDED",
            status_code=403,
        )

    now = _utcnow()
    inferred_identity, inferred_verification = infer_source_identity(
        payload.endpoint_url, payload.name
    )
    source = Source(
        workspace_id=workspace_id,
        created_by_id=user_id,
        name=payload.name.strip(),
        connector_type=payload.connector_type,
        endpoint_url=payload.endpoint_url,
        poll_interval_seconds=payload.poll_interval_seconds,
        poll_schedule=payload.poll_schedule.strip(),
        is_active=payload.is_active,
        source_identity=(payload.source_identity or inferred_identity).strip(),
        verification_status=payload.verification_status or inferred_verification,
        health_status="healthy" if payload.is_active else "paused",
        max_retries=payload.max_retries,
        config_json=dict(payload.config_json),
        next_poll_at=(
            (now + timedelta(seconds=payload.poll_interval_seconds)) if payload.is_active else None
        ),
    )
    db.add(source)
    db.commit()
    db.refresh(source)
    return source


def list_sources(db: Session, *, workspace_id: uuid.UUID) -> list[Source]:
    """List all non-deleted sources for a workspace."""
    return list(
        db.scalars(
            select(Source)
            .where(
                Source.workspace_id == workspace_id,
                Source.deleted_at.is_(None),
            )
            .order_by(Source.created_at.desc())
        ).all()
    )


def update_source(
    db: Session,
    *,
    source: Source,
    payload: UpdateSourceRequest,
) -> Source:
    """Update a registered source and recalculate next_poll_at when schedule/active changes."""
    now = _utcnow()
    if payload.name is not None:
        source.name = payload.name.strip()
    if payload.connector_type is not None:
        source.connector_type = payload.connector_type
    if payload.endpoint_url is not None:
        source.endpoint_url = payload.endpoint_url
    if payload.poll_interval_seconds is not None:
        source.poll_interval_seconds = payload.poll_interval_seconds
    if payload.poll_schedule is not None:
        source.poll_schedule = payload.poll_schedule.strip()
    if payload.config_json is not None:
        source.config_json = dict(payload.config_json)
    if payload.source_identity is not None:
        source.source_identity = payload.source_identity.strip()
    if payload.verification_status is not None:
        source.verification_status = payload.verification_status
    if payload.max_retries is not None:
        source.max_retries = payload.max_retries
    if payload.is_active is not None:
        source.is_active = payload.is_active

    if source.is_active:
        source.next_poll_at = now + timedelta(seconds=source.poll_interval_seconds)
        if source.health_status == "paused":
            source.health_status = "healthy" if source.consecutive_failures == 0 else "degraded"
    else:
        source.next_poll_at = None
        source.health_status = "paused"

    db.add(source)
    db.commit()
    db.refresh(source)
    return source


def delete_source(db: Session, *, source: Source) -> None:
    """Soft-delete a source and deactivate future polling."""
    source.is_active = False
    source.next_poll_at = None
    source.soft_delete()
    db.add(source)
    db.commit()


def fetch_source_payload(
    endpoint_url: str,
    *,
    config_json: dict[str, Any] | None = None,
    timeout: float = 5.0,
) -> tuple[int, str, str]:
    """Fetch raw RSS/Atom/JSON content from a source endpoint over HTTP(S)."""
    headers: dict[str, str] = {
        "User-Agent": "DiscoverX-AI-Ingestor/1.0",
        "Accept": (
            "application/rss+xml, application/atom+xml, application/xml, application/json, */*"
        ),
    }
    extra_headers = (config_json or {}).get("headers")
    if isinstance(extra_headers, dict):
        for k, v in extra_headers.items():
            headers[str(k)] = str(v)

    req = urllib.request.Request(endpoint_url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status_code = int(getattr(resp, "status", 200))
        content_type = str(resp.headers.get("Content-Type", "application/octet-stream")).split(";")[
            0
        ]
        body = resp.read().decode("utf-8", errors="replace")
        return status_code, content_type.strip(), body


def test_source_connection(db: Session, *, source: Source) -> SourceTestResponse:
    """Verify connectivity and payload parsing for a registered source."""
    started = time.monotonic()
    now = _utcnow()
    try:
        http_status, _content_type, raw_body = fetch_source_payload(
            source.endpoint_url,
            config_json=source.config_json,
        )
        items = parse_source_payload(
            source.connector_type,
            raw_body,
            default_publisher=source.name,
            base_url=source.endpoint_url,
        )
        latency_ms = int((time.monotonic() - started) * 1000)
        source.last_test_status = "ok"
        source.last_test_at = now
        source.last_error = None
        db.add(source)
        db.commit()
        return SourceTestResponse(
            source_id=source.id,
            status="ok",
            http_status=http_status,
            connector_type=source.connector_type,
            items_detected=len(items),
            latency_ms=latency_ms,
            message=f"Connected and parsed {len(items)} item(s)",
        )
    except (urllib.error.URLError, TimeoutError, ValueError, Exception) as exc:
        latency_ms = int((time.monotonic() - started) * 1000)
        source.last_test_status = "error"
        source.last_test_at = now
        source.last_error = str(exc)
        db.add(source)
        db.commit()
        return SourceTestResponse(
            source_id=source.id,
            status="error",
            http_status=getattr(exc, "code", None),
            connector_type=source.connector_type,
            items_detected=0,
            latency_ms=latency_ms,
            message=str(exc),
        )


def _find_duplicate_article(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    canonical_url_hash: str,
    content_hash: str,
    embedding: list[float],
) -> tuple[uuid.UUID, str, float] | None:
    """Detect duplicate articles via exact URL, text content hash, or semantic vector match."""
    exact_url_match = db.scalar(
        select(NormalizedArticle)
        .where(
            NormalizedArticle.workspace_id == workspace_id,
            NormalizedArticle.canonical_url_hash == canonical_url_hash,
            NormalizedArticle.is_duplicate.is_(False),
        )
        .order_by(NormalizedArticle.created_at.asc())
        .limit(1)
    )
    if exact_url_match is not None:
        return exact_url_match.id, "exact_url", 1.0

    text_match = db.scalar(
        select(NormalizedArticle)
        .where(
            NormalizedArticle.workspace_id == workspace_id,
            NormalizedArticle.content_hash == content_hash,
            NormalizedArticle.is_duplicate.is_(False),
        )
        .order_by(NormalizedArticle.created_at.asc())
        .limit(1)
    )
    if text_match is not None:
        return text_match.id, "text_hash", 1.0

    dialect_name = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect_name == "postgresql":
        vec_literal = "[" + ",".join(f"{float(v):.6f}" for v in embedding) + "]"
        row = db.execute(
            text(
                """
                SELECT id, 1 - (embedding <=> CAST(:vec AS vector)) AS similarity
                FROM normalized_articles
                WHERE workspace_id = :ws_id
                  AND is_duplicate = false
                  AND embedding IS NOT NULL
                ORDER BY embedding <=> CAST(:vec AS vector) ASC
                LIMIT 1
                """
            ),
            {"vec": vec_literal, "ws_id": str(workspace_id)},
        ).first()
        if (
            row is not None
            and row[1] is not None
            and float(row[1]) >= SEMANTIC_SIMILARITY_THRESHOLD
        ):
            return uuid.UUID(str(row[0])), "semantic", round(float(row[1]), 4)
        return None

    candidates = db.scalars(
        select(NormalizedArticle).where(
            NormalizedArticle.workspace_id == workspace_id,
            NormalizedArticle.is_duplicate.is_(False),
            NormalizedArticle.embedding.is_not(None),
        )
    ).all()
    best_id: uuid.UUID | None = None
    best_score = 0.0
    for candidate in candidates:
        if not candidate.embedding:
            continue
        score = cosine_similarity(embedding, candidate.embedding)
        if score >= SEMANTIC_SIMILARITY_THRESHOLD and score > best_score:
            best_score = score
            best_id = candidate.id

    if best_id is not None:
        return best_id, "semantic", round(best_score, 4)
    return None


def _find_existing_event_for_article(
    db: Session,
    article: NormalizedArticle,
) -> DiscoveryEvent | None:
    existing_attr = db.scalar(
        select(EventAttribution).where(EventAttribution.article_id == article.id)
    )
    if existing_attr is not None:
        existing_event = db.scalar(
            select(DiscoveryEvent).where(DiscoveryEvent.id == existing_attr.discovery_event_id)
        )
        if existing_event is not None:
            return existing_event

    if not (article.is_duplicate and article.duplicate_of_id is not None):
        return None

    primary_attr = db.scalar(
        select(EventAttribution).where(EventAttribution.article_id == article.duplicate_of_id)
    )
    if primary_attr is not None:
        event = db.scalar(
            select(DiscoveryEvent).where(DiscoveryEvent.id == primary_attr.discovery_event_id)
        )
        if event is not None:
            return event

    return db.scalar(
        select(DiscoveryEvent).where(DiscoveryEvent.primary_article_id == article.duplicate_of_id)
    )


def _create_discovery_event_for_article(
    db: Session,
    article: NormalizedArticle,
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
        embedding=article.embedding,
    )
    db.add(target_event)
    db.flush()
    return target_event


def _update_event_aggregates(
    db: Session,
    target_event: DiscoveryEvent,
    article: NormalizedArticle,
) -> None:
    attrs = db.scalars(
        select(EventAttribution).where(EventAttribution.discovery_event_id == target_event.id)
    ).all()
    target_event.article_count = len(attrs)
    target_event.source_count = len({a.source_id for a in attrs})
    pub_dates = [_ensure_utc(a.published_at) for a in attrs if a.published_at is not None]
    target_event.earliest_published_at = min(pub_dates) if pub_dates else None
    target_event.latest_published_at = max(pub_dates) if pub_dates else None

    merged_categories = list(target_event.categories or [])
    for cat in classify_discovery(article.title, article.content_text):
        if cat not in merged_categories:
            merged_categories.append(cat)
    target_event.categories = merged_categories

    merged_entities = list(target_event.entities or [])
    for ent in extract_entities(article.title, article.content_text):
        if ent not in merged_entities:
            merged_entities.append(ent)
    target_event.entities = merged_entities

    db.add(target_event)
    db.flush()


def _record_discovery_history_and_notify(
    db: Session,
    target_event: DiscoveryEvent,
    article: NormalizedArticle,
    source: Source,
    attribution: EventAttribution,
    created_new: bool,
) -> None:
    from app.modules.discoveries.agent import run_discovery_agent_for_event
    from app.modules.discoveries.models import DiscoveryEventHistory

    now = datetime.now(UTC)
    source_label = article.publisher or source.name
    if created_new:
        db.add(
            DiscoveryEventHistory(
                workspace_id=target_event.workspace_id,
                discovery_event_id=target_event.id,
                event_type="event_created",
                actor="ingestion_pipeline",
                summary=f"Created discovery event from {source_label}",
                metadata_json={
                    "source_id": str(source.id),
                    "article_id": str(article.id),
                    "source_url": article.canonical_url,
                },
                occurred_at=now,
            )
        )
    else:
        db.add(
            DiscoveryEventHistory(
                workspace_id=target_event.workspace_id,
                discovery_event_id=target_event.id,
                event_type="attribution_added",
                actor="clustering_engine",
                summary=f"Clustered {attribution.match_type} attribution from {source_label}",
                metadata_json={
                    "source_id": str(source.id),
                    "article_id": str(article.id),
                    "match_type": attribution.match_type,
                    "match_score": attribution.match_score,
                },
                occurred_at=now,
            )
        )

    run_discovery_agent_for_event(db, event=target_event, record_history=True)
    if created_new and target_event.importance_score >= 0.60:
        from app.modules.notifications.service import emit_notification

        emit_notification(
            db,
            event_type="important_discovery",
            title=f"Important discovery: {target_event.title[:120]}",
            message=(
                f"High-importance discovery ({target_event.primary_category}, "
                f"score {target_event.importance_score:.2f}) from {source_label}."
            ),
            workspace_id=target_event.workspace_id,
            action_url="/discover",
            metadata={
                "discovery_event_id": str(target_event.id),
                "importance_score": target_event.importance_score,
                "category": target_event.primary_category,
            },
            commit=False,
        )


def _attach_article_to_discovery_event(
    db: Session,
    *,
    article: NormalizedArticle,
    source: Source,
) -> DiscoveryEvent:
    """Cluster a normalized article into a DiscoveryEvent with per-source attribution."""
    existing_attr = db.scalar(
        select(EventAttribution).where(EventAttribution.article_id == article.id)
    )
    target_event = _find_existing_event_for_article(db, article)
    if existing_attr is not None and target_event is not None:
        return target_event

    created_new = target_event is None
    if target_event is None:
        target_event = _create_discovery_event_for_article(db, article)

    attribution = EventAttribution(
        workspace_id=article.workspace_id,
        discovery_event_id=target_event.id,
        article_id=article.id,
        source_id=source.id,
        source_url=article.canonical_url,
        publisher=article.publisher,
        published_at=article.published_at,
        source_identity=source.source_identity,
        verification_status=source.verification_status,
        match_type=article.duplicate_match_type or "primary",
        match_score=article.duplicate_score if article.duplicate_score is not None else 1.0,
    )
    db.add(attribution)
    db.flush()

    _update_event_aggregates(db, target_event, article)
    _record_discovery_history_and_notify(
        db, target_event, article, source, attribution, created_new
    )
    return target_event


def cluster_workspace_articles(db: Session, *, workspace_id: uuid.UUID) -> list[DiscoveryEvent]:
    """Cluster any unattributed articles in a workspace into discovery events."""
    articles = db.scalars(
        select(NormalizedArticle)
        .where(NormalizedArticle.workspace_id == workspace_id)
        .order_by(NormalizedArticle.is_duplicate.asc(), NormalizedArticle.created_at.asc())
    ).all()
    sources_by_id = {
        s.id: s for s in db.scalars(select(Source).where(Source.workspace_id == workspace_id)).all()
    }
    for article in articles:
        src = sources_by_id.get(article.source_id)
        if src is not None:
            _attach_article_to_discovery_event(db, article=article, source=src)
    db.commit()
    return list_discovery_events(db, workspace_id=workspace_id)


def list_discovery_events(
    db: Session, *, workspace_id: uuid.UUID, limit: int = 100
) -> list[DiscoveryEvent]:
    """List clustered discovery events with per-source attributions for a workspace."""
    events = list(
        db.scalars(
            select(DiscoveryEvent)
            .where(DiscoveryEvent.workspace_id == workspace_id)
            .order_by(DiscoveryEvent.created_at.desc())
            .limit(limit)
        ).all()
    )
    for event in events:
        _ = event.attributions
    return events


def _create_ingestion_run(
    db: Session,
    *,
    source: Source,
    idempotency_key: str | None,
    raise_on_duplicate_run: bool,
    retry_of_run_id: uuid.UUID | None,
    retry_count: int,
    now: datetime,
) -> IngestionRun | None:
    effective_key = idempotency_key or compute_window_idempotency_key(
        source.id, source.poll_interval_seconds, at=now
    )
    run = IngestionRun(
        workspace_id=source.workspace_id,
        source_id=source.id,
        idempotency_key=effective_key,
        status="running",
        retry_count=retry_count,
        retry_of_run_id=retry_of_run_id,
        outcome="pending",
        window_start=now - timedelta(seconds=source.poll_interval_seconds),
        window_end=now,
        started_at=now,
    )
    db.add(run)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if raise_on_duplicate_run:
            raise ConflictError(
                "Duplicate ingestion run prevented by idempotency constraint",
                details={"source_id": str(source.id), "idempotency_key": effective_key},
            ) from exc
        return None
    return run


def _resolve_source_payload(
    source: Source,
    *,
    raw_content: str | None,
    content_type: str | None,
) -> tuple[str, str]:
    if raw_content is not None:
        resolved_ct = content_type or (
            "application/json" if source.connector_type == "api" else "application/xml"
        )
        return resolved_ct, raw_content
    _status, resolved_ct, resolved_body = fetch_source_payload(
        source.endpoint_url,
        config_json=source.config_json,
    )
    return resolved_ct, resolved_body


def _process_feed_items(
    db: Session,
    *,
    source: Source,
    run: IngestionRun,
    items: list[Any],
    resolved_ct: str,
    now: datetime,
) -> tuple[int, int]:
    new_count = 0
    duplicate_count = 0
    for item in items:
        raw_fragment = item.raw_fragment or json.dumps({"url": item.url, "title": item.title})
        raw_payload = RawPayload(
            workspace_id=source.workspace_id,
            source_id=source.id,
            ingestion_run_id=run.id,
            external_id=item.external_id,
            content_type=resolved_ct,
            payload_hash=sha256_hex(raw_fragment),
            raw_body=raw_fragment,
            fetched_at=now,
        )
        db.add(raw_payload)
        db.flush()

        canonical = canonicalize_url(item.url)
        url_hash = sha256_hex(canonical)
        content_hash = compute_content_hash(item.title, item.content_text)
        embedding = compute_text_embedding(item.title, item.content_text)

        dup = _find_duplicate_article(
            db,
            workspace_id=source.workspace_id,
            canonical_url_hash=url_hash,
            content_hash=content_hash,
            embedding=embedding,
        )
        if dup is not None:
            duplicate_count += 1
        else:
            new_count += 1

        article = NormalizedArticle(
            workspace_id=source.workspace_id,
            source_id=source.id,
            raw_payload_id=raw_payload.id,
            canonical_url=canonical,
            canonical_url_hash=url_hash,
            title=item.title[:512],
            content_text=item.content_text,
            content_hash=content_hash,
            publisher=item.publisher[:255],
            author=item.author[:255] if item.author else None,
            published_at=item.published_at,
            embedding=embedding,
            is_duplicate=dup is not None,
            duplicate_of_id=dup[0] if dup else None,
            duplicate_match_type=dup[1] if dup else None,
            duplicate_score=dup[2] if dup else None,
        )
        db.add(article)
        db.flush()
        _attach_article_to_discovery_event(db, article=article, source=source)

    return new_count, duplicate_count


def _mark_ingestion_success(
    db: Session,
    *,
    source: Source,
    run: IngestionRun,
    total_items: int,
    new_count: int,
    duplicate_count: int,
    retry_of_run_id: uuid.UUID | None,
) -> IngestionRun:
    run.status = "completed"
    run.outcome = "retried_success" if retry_of_run_id is not None else "success"
    run.fetched_count = total_items
    run.new_count = new_count
    run.duplicate_count = duplicate_count
    run.completed_at = _utcnow()

    source.last_polled_at = run.completed_at
    source.last_success_at = run.completed_at
    source.next_poll_at = run.completed_at + timedelta(seconds=source.poll_interval_seconds)
    source.last_error = None
    source.consecutive_failures = 0
    source.retry_count = 0
    source.next_retry_at = None
    source.health_status = "healthy"
    db.add(run)
    db.add(source)
    db.commit()
    db.refresh(run)
    return run


def _mark_ingestion_failure(
    db: Session,
    *,
    source: Source,
    run: IngestionRun,
    exc: Exception,
    retry_of_run_id: uuid.UUID | None,
) -> IngestionRun:
    failed_at = _utcnow()
    run.status = "failed"
    run.outcome = "retried_failed" if retry_of_run_id is not None else "failed"
    run.error_message = str(exc)
    run.completed_at = failed_at

    source.consecutive_failures = (source.consecutive_failures or 0) + 1
    source.total_failures = (source.total_failures or 0) + 1
    source.last_failure_at = failed_at
    source.last_error = str(exc)
    source.retry_count = source.consecutive_failures
    if source.consecutive_failures <= source.max_retries:
        backoff_seconds = min(3600, 60 * (2 ** max(0, source.consecutive_failures - 1)))
        source.next_retry_at = failed_at + timedelta(seconds=backoff_seconds)
        source.health_status = "degraded"
    else:
        source.next_retry_at = None
        source.health_status = "failing"

    db.add(run)
    db.add(source)
    db.commit()
    db.refresh(run)
    return run


def ingest_source(
    db: Session,
    *,
    source: Source,
    idempotency_key: str | None = None,
    raw_content: str | None = None,
    content_type: str | None = None,
    raise_on_duplicate_run: bool = True,
    retry_of_run_id: uuid.UUID | None = None,
    retry_count: int = 0,
) -> IngestionRun | None:
    """Execute an idempotent ingestion run, store raw payloads, normalize, and cluster."""
    if not source.is_active:
        raise BadRequestError("Cannot ingest an inactive source")

    now = _utcnow()
    run = _create_ingestion_run(
        db,
        source=source,
        idempotency_key=idempotency_key,
        raise_on_duplicate_run=raise_on_duplicate_run,
        retry_of_run_id=retry_of_run_id,
        retry_count=retry_count,
        now=now,
    )
    if run is None:
        return None

    try:
        resolved_ct, resolved_body = _resolve_source_payload(
            source, raw_content=raw_content, content_type=content_type
        )
        items = parse_source_payload(
            source.connector_type,
            resolved_body,
            default_publisher=source.name,
            base_url=source.endpoint_url,
        )
        new_count, duplicate_count = _process_feed_items(
            db, source=source, run=run, items=items, resolved_ct=resolved_ct, now=now
        )
        return _mark_ingestion_success(
            db,
            source=source,
            run=run,
            total_items=len(items),
            new_count=new_count,
            duplicate_count=duplicate_count,
            retry_of_run_id=retry_of_run_id,
        )
    except Exception as exc:
        return _mark_ingestion_failure(
            db, source=source, run=run, exc=exc, retry_of_run_id=retry_of_run_id
        )


def compute_retry_status(source: Source) -> str:
    """Compute a human-readable retry status for a source."""
    if not source.is_active:
        return "paused"
    if source.consecutive_failures == 0:
        return "none"
    if source.consecutive_failures <= source.max_retries and source.next_retry_at is not None:
        return "scheduled"
    return "exhausted"


def get_source_health(db: Session, *, source: Source) -> SourceHealthResponse:
    """Return source health, failure counters, retry status, and recent ingestion history."""
    recent_runs = db.scalars(
        select(IngestionRun)
        .where(IngestionRun.source_id == source.id)
        .order_by(IngestionRun.started_at.desc())
        .limit(20)
    ).all()
    return SourceHealthResponse(
        source_id=source.id,
        workspace_id=source.workspace_id,
        name=source.name,
        is_active=source.is_active,
        source_identity=source.source_identity,
        verification_status=source.verification_status,
        health_status=source.health_status if source.is_active else "paused",
        retry_status=compute_retry_status(source),
        consecutive_failures=source.consecutive_failures,
        total_failures=source.total_failures,
        retry_count=source.retry_count,
        max_retries=source.max_retries,
        next_retry_at=source.next_retry_at,
        last_error=source.last_error,
        last_success_at=source.last_success_at,
        last_failure_at=source.last_failure_at,
        recent_runs=[serialize_run(r) for r in recent_runs],
    )


def retry_source_ingestion(
    db: Session,
    *,
    source: Source,
    run_id: uuid.UUID | None = None,
    raw_content: str | None = None,
    content_type: str | None = None,
) -> IngestionRun:
    """Retry a failed ingestion run and record retry count and outcome in ingestion history."""
    target_run: IngestionRun | None = None
    if run_id is not None:
        target_run = db.scalar(
            select(IngestionRun).where(
                IngestionRun.id == run_id,
                IngestionRun.source_id == source.id,
            )
        )
        if target_run is None:
            raise NotFoundError("Ingestion run not found")
    else:
        target_run = db.scalar(
            select(IngestionRun)
            .where(
                IngestionRun.source_id == source.id,
                IngestionRun.status == "failed",
            )
            .order_by(IngestionRun.started_at.desc())
            .limit(1)
        )
        if target_run is None:
            raise BadRequestError("No failed ingestion run found to retry")

    next_retry_count = (target_run.retry_count or 0) + 1
    retry_key = f"retry:{target_run.id}:{next_retry_count}:{uuid.uuid4().hex[:8]}"
    retried_run = ingest_source(
        db,
        source=source,
        idempotency_key=retry_key,
        raw_content=raw_content,
        content_type=content_type,
        raise_on_duplicate_run=False,
        retry_of_run_id=target_run.id,
        retry_count=next_retry_count,
    )
    assert retried_run is not None
    return retried_run
