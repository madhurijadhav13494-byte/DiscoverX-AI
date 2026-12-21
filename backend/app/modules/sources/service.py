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
    IngestionRun,
    NormalizedArticle,
    RawPayload,
    Source,
)
from app.modules.sources.normalization import (
    canonicalize_url,
    compute_content_hash,
    compute_text_embedding,
    cosine_similarity,
    parse_source_payload,
    sha256_hex,
)
from app.modules.sources.schemas import (
    CreateSourceRequest,
    IngestionRunSummary,
    NormalizedArticleSummary,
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
        error_message=run.error_message,
        started_at=run.started_at,
        completed_at=run.completed_at,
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
    source = Source(
        workspace_id=workspace_id,
        created_by_id=user_id,
        name=payload.name.strip(),
        connector_type=payload.connector_type,
        endpoint_url=payload.endpoint_url,
        poll_interval_seconds=payload.poll_interval_seconds,
        poll_schedule=payload.poll_schedule.strip(),
        is_active=payload.is_active,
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
    if payload.is_active is not None:
        source.is_active = payload.is_active

    if source.is_active:
        source.next_poll_at = now + timedelta(seconds=source.poll_interval_seconds)
    else:
        source.next_poll_at = None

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


def ingest_source(
    db: Session,
    *,
    source: Source,
    idempotency_key: str | None = None,
    raw_content: str | None = None,
    content_type: str | None = None,
    raise_on_duplicate_run: bool = True,
) -> IngestionRun | None:
    """Execute an idempotent ingestion run, store raw payloads, normalize, and deduplicate."""
    if not source.is_active:
        raise BadRequestError("Cannot ingest an inactive source")

    now = _utcnow()
    effective_key = idempotency_key or compute_window_idempotency_key(
        source.id, source.poll_interval_seconds, at=now
    )

    run = IngestionRun(
        workspace_id=source.workspace_id,
        source_id=source.id,
        idempotency_key=effective_key,
        status="running",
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

    try:
        if raw_content is not None:
            resolved_body = raw_content
            resolved_ct = content_type or (
                "application/json" if source.connector_type == "api" else "application/xml"
            )
        else:
            _status, resolved_ct, resolved_body = fetch_source_payload(
                source.endpoint_url,
                config_json=source.config_json,
            )

        items = parse_source_payload(
            source.connector_type,
            resolved_body,
            default_publisher=source.name,
            base_url=source.endpoint_url,
        )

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
            is_dup = dup is not None
            if is_dup:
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
                is_duplicate=is_dup,
                duplicate_of_id=dup[0] if dup else None,
                duplicate_match_type=dup[1] if dup else None,
                duplicate_score=dup[2] if dup else None,
            )
            db.add(article)
            db.flush()

        run.status = "completed"
        run.fetched_count = len(items)
        run.new_count = new_count
        run.duplicate_count = duplicate_count
        run.completed_at = _utcnow()

        source.last_polled_at = run.completed_at
        source.next_poll_at = run.completed_at + timedelta(seconds=source.poll_interval_seconds)
        source.last_error = None
        db.add(run)
        db.add(source)
        db.commit()
        db.refresh(run)
        return run
    except Exception as exc:
        run.status = "failed"
        run.error_message = str(exc)
        run.completed_at = _utcnow()
        source.last_error = str(exc)
        db.add(run)
        db.add(source)
        db.commit()
        db.refresh(run)
        return run
