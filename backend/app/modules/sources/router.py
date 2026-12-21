from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.identity.dependencies import (
    get_workspace_context,
    require_roles,
    require_subscription_feature,
)
from app.modules.identity.schemas import AuthContext
from app.modules.sources.models import IngestionRun, NormalizedArticle, RawPayload
from app.modules.sources.schemas import (
    CreateSourceRequest,
    DiscoveryEventSummary,
    IngestionRunSummary,
    IngestSourceRequest,
    NormalizedArticleSummary,
    RawPayloadSummary,
    RetryIngestionRequest,
    SourceHealthResponse,
    SourceSummary,
    SourceTestResponse,
    UpdateSourceRequest,
)
from app.modules.sources.service import (
    cluster_workspace_articles,
    create_source,
    delete_source,
    get_source_health,
    get_workspace_source_or_404,
    ingest_source,
    list_discovery_events,
    list_sources,
    retry_source_ingestion,
    serialize_article,
    serialize_discovery_event,
    serialize_run,
    serialize_source,
    test_source_connection,
    update_source,
)

router = APIRouter(prefix="/api/v1/sources", tags=["sources"])


@router.post("", response_model=SourceSummary, status_code=status.HTTP_201_CREATED)
def create_source_endpoint(
    payload: CreateSourceRequest,
    context: Annotated[AuthContext, Depends(require_roles("owner", "admin"))],
    _entitled: Annotated[AuthContext, Depends(require_subscription_feature("discovery_basic"))],
    db: Annotated[Session, Depends(get_db)],
) -> SourceSummary:
    """Register a new RSS, Atom, or API source for the active workspace."""
    source = create_source(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        payload=payload,
    )
    return serialize_source(source)


@router.get("", response_model=list[SourceSummary])
def list_sources_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[SourceSummary]:
    """List registered sources in the active workspace."""
    return [serialize_source(s) for s in list_sources(db, workspace_id=context.workspace_id)]


@router.get("/articles", response_model=list[NormalizedArticleSummary])
def list_normalized_articles_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    source_id: Annotated[uuid.UUID | None, Query()] = None,
    include_duplicates: Annotated[bool, Query()] = True,
) -> list[NormalizedArticleSummary]:
    """List normalized articles for the active workspace."""
    stmt = select(NormalizedArticle).where(NormalizedArticle.workspace_id == context.workspace_id)
    if source_id is not None:
        stmt = stmt.where(NormalizedArticle.source_id == source_id)
    if not include_duplicates:
        stmt = stmt.where(NormalizedArticle.is_duplicate.is_(False))
    articles = db.scalars(stmt.order_by(NormalizedArticle.created_at.desc()).limit(200)).all()
    return [serialize_article(a) for a in articles]


@router.get("/events", response_model=list[DiscoveryEventSummary])
def list_discovery_events_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    category: Annotated[str | None, Query()] = None,
) -> list[DiscoveryEventSummary]:
    """List clustered discovery events with per-source attributions."""
    events = list_discovery_events(db, workspace_id=context.workspace_id)
    if category:
        events = [e for e in events if category in (e.categories or [])]
    return [serialize_discovery_event(e) for e in events]


@router.post("/events/cluster", response_model=list[DiscoveryEventSummary])
def cluster_discovery_events_endpoint(
    context: Annotated[AuthContext, Depends(require_roles("owner", "admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[DiscoveryEventSummary]:
    """Cluster normalized articles in the active workspace into discovery events."""
    events = cluster_workspace_articles(db, workspace_id=context.workspace_id)
    return [serialize_discovery_event(e) for e in events]


@router.get("/{source_id}", response_model=SourceSummary)
def get_source_endpoint(
    source_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> SourceSummary:
    """Fetch a single source by ID within the active workspace."""
    source = get_workspace_source_or_404(
        db,
        workspace_id=context.workspace_id,
        source_id=source_id,
    )
    return serialize_source(source)


@router.patch("/{source_id}", response_model=SourceSummary)
def update_source_endpoint(
    source_id: uuid.UUID,
    payload: UpdateSourceRequest,
    context: Annotated[AuthContext, Depends(require_roles("owner", "admin"))],
    _entitled: Annotated[AuthContext, Depends(require_subscription_feature("discovery_basic"))],
    db: Annotated[Session, Depends(get_db)],
) -> SourceSummary:
    """Update a source's endpoint, schedule, or active state."""
    source = get_workspace_source_or_404(
        db,
        workspace_id=context.workspace_id,
        source_id=source_id,
    )
    updated = update_source(db, source=source, payload=payload)
    return serialize_source(updated)


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_source_endpoint(
    source_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(require_roles("owner", "admin"))],
    _entitled: Annotated[AuthContext, Depends(require_subscription_feature("discovery_basic"))],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """Soft-delete a source and stop future scheduled polls."""
    source = get_workspace_source_or_404(
        db,
        workspace_id=context.workspace_id,
        source_id=source_id,
    )
    delete_source(db, source=source)


@router.post("/{source_id}/test", response_model=SourceTestResponse)
def test_source_endpoint(
    source_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(require_roles("owner", "admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> SourceTestResponse:
    """Test connectivity and feed parsing for a registered source."""
    source = get_workspace_source_or_404(
        db,
        workspace_id=context.workspace_id,
        source_id=source_id,
    )
    return test_source_connection(db, source=source)


@router.post(
    "/{source_id}/ingest",
    response_model=IngestionRunSummary,
    status_code=status.HTTP_201_CREATED,
)
def ingest_source_endpoint(
    source_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(require_roles("owner", "admin"))],
    _entitled: Annotated[AuthContext, Depends(require_subscription_feature("discovery_basic"))],
    db: Annotated[Session, Depends(get_db)],
    payload: IngestSourceRequest | None = None,
) -> IngestionRunSummary:
    """Trigger an idempotent ingestion run for a registered source."""
    source = get_workspace_source_or_404(
        db,
        workspace_id=context.workspace_id,
        source_id=source_id,
    )
    req = payload or IngestSourceRequest()
    run = ingest_source(
        db,
        source=source,
        idempotency_key=req.idempotency_key,
        raw_content=req.raw_content,
        content_type=req.content_type,
        raise_on_duplicate_run=True,
    )
    assert run is not None
    return serialize_run(run)


@router.get("/{source_id}/runs", response_model=list[IngestionRunSummary])
def list_source_runs_endpoint(
    source_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[IngestionRunSummary]:
    """List ingestion runs recorded for a source."""
    source = get_workspace_source_or_404(
        db,
        workspace_id=context.workspace_id,
        source_id=source_id,
    )
    runs = db.scalars(
        select(IngestionRun)
        .where(IngestionRun.source_id == source.id)
        .order_by(IngestionRun.started_at.desc())
        .limit(50)
    ).all()
    return [serialize_run(r) for r in runs]


@router.get("/{source_id}/history", response_model=list[IngestionRunSummary])
def list_source_history_endpoint(
    source_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[IngestionRunSummary]:
    """List ingestion history (including retry counts and outcomes) for a source."""
    source = get_workspace_source_or_404(
        db,
        workspace_id=context.workspace_id,
        source_id=source_id,
    )
    runs = db.scalars(
        select(IngestionRun)
        .where(IngestionRun.source_id == source.id)
        .order_by(IngestionRun.started_at.desc())
        .limit(50)
    ).all()
    return [serialize_run(r) for r in runs]


@router.get("/{source_id}/health", response_model=SourceHealthResponse)
def get_source_health_endpoint(
    source_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(require_roles("owner", "admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> SourceHealthResponse:
    """View source health, failure counters, retry status, last error, and recent history."""
    source = get_workspace_source_or_404(
        db,
        workspace_id=context.workspace_id,
        source_id=source_id,
    )
    return get_source_health(db, source=source)


@router.post(
    "/{source_id}/retry",
    response_model=IngestionRunSummary,
    status_code=status.HTTP_201_CREATED,
)
def retry_source_ingestion_endpoint(
    source_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(require_roles("owner", "admin"))],
    _entitled: Annotated[AuthContext, Depends(require_subscription_feature("discovery_basic"))],
    db: Annotated[Session, Depends(get_db)],
    payload: RetryIngestionRequest | None = None,
) -> IngestionRunSummary:
    """Retry a failed ingestion run and record retry count and outcome."""
    source = get_workspace_source_or_404(
        db,
        workspace_id=context.workspace_id,
        source_id=source_id,
    )
    req = payload or RetryIngestionRequest()
    run = retry_source_ingestion(
        db,
        source=source,
        run_id=req.run_id,
        raw_content=req.raw_content,
        content_type=req.content_type,
    )
    return serialize_run(run)


@router.get("/{source_id}/raw-payloads", response_model=list[RawPayloadSummary])
def list_source_raw_payloads_endpoint(
    source_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[RawPayloadSummary]:
    """List raw payloads stored for a source."""
    source = get_workspace_source_or_404(
        db,
        workspace_id=context.workspace_id,
        source_id=source_id,
    )
    payloads = db.scalars(
        select(RawPayload)
        .where(RawPayload.source_id == source.id)
        .order_by(RawPayload.fetched_at.desc())
        .limit(100)
    ).all()
    return [
        RawPayloadSummary(
            id=p.id,
            ingestion_run_id=p.ingestion_run_id,
            source_id=p.source_id,
            external_id=p.external_id,
            content_type=p.content_type,
            payload_hash=p.payload_hash,
            storage_key=p.storage_key,
            fetched_at=p.fetched_at,
        )
        for p in payloads
    ]
