from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.agents.observability import record_provider_usage
from app.agents.research import run_research_graph
from app.core.config import Settings, get_settings
from app.core.errors import ConflictError, NotFoundError
from app.db.session import get_session_factory
from app.modules.billing.service import (
    OPERATION_CREDIT_COSTS,
    enforce_credits,
    record_ai_usage,
)
from app.modules.discoveries.models import AgentRun
from app.modules.research.models import (
    ResearchClaim,
    ResearchJob,
    ResearchReport,
    ResearchSource,
)
from app.modules.research.schemas import (
    FollowUpResearchRequest,
    ResearchJobStatusResponse,
    ResearchReportResponse,
    ResearchRequest,
)
from app.modules.sources.models import DiscoveryEvent, EventAttribution, NormalizedArticle

logger = logging.getLogger(__name__)

RESEARCH_TOOLS = [
    "retrieve_original_announcement",
    "collect_supporting_sources",
    "read_available_documentation",
    "extract_key_claims",
    "cross_check_facts",
    "compare_related_technologies",
    "synthesize_verified_report",
]


def _serialize_dt(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _estimate_tokens(text: str) -> int:
    return max(1, len(text.split()) * 2)


def _estimate_cost_usd(input_tokens: int, output_tokens: int) -> float:
    # Deterministic per-1k token pricing estimate for observability
    return round((input_tokens * 0.0000015) + (output_tokens * 0.000006), 6)


def _to_job_status_response(job: ResearchJob) -> ResearchJobStatusResponse:
    return ResearchJobStatusResponse(
        id=job.id,
        workspace_id=job.workspace_id,
        discovery_event_id=job.discovery_event_id,
        parent_job_id=job.parent_job_id,
        agent_run_id=job.agent_run_id,
        status=job.status,  # type: ignore[arg-type]
        focus_prompt=job.focus_prompt,
        model_name=job.model_name,
        tools_used=list(job.tools_used or []),
        max_steps=job.max_steps,
        steps_taken=job.steps_taken,
        max_tokens=job.max_tokens,
        input_tokens=job.input_tokens,
        output_tokens=job.output_tokens,
        total_tokens=job.total_tokens,
        estimated_cost_usd=job.estimated_cost_usd,
        duration_ms=job.duration_ms,
        error_message=job.error_message,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        report_id=job.report.id if job.report is not None else None,
    )


def enqueue_research_job(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    payload: ResearchRequest,
) -> ResearchJob:
    """Create and persist a queued ResearchJob for a workspace discovery."""
    event = db.scalar(
        select(DiscoveryEvent).where(
            DiscoveryEvent.id == payload.discovery_event_id,
            DiscoveryEvent.workspace_id == workspace_id,
        )
    )
    if event is None:
        raise NotFoundError("Discovery event not found in this workspace")

    if payload.parent_job_id is not None:
        parent = db.scalar(
            select(ResearchJob).where(
                ResearchJob.id == payload.parent_job_id,
                ResearchJob.workspace_id == workspace_id,
            )
        )
        if parent is None:
            raise NotFoundError("Parent research job not found in this workspace")

    op_type = "research_followup" if payload.parent_job_id is not None else "research_report"
    enforce_credits(
        db,
        workspace_id=workspace_id,
        required_credits=OPERATION_CREDIT_COSTS[op_type],
        operation_type=op_type,
    )

    job = ResearchJob(
        workspace_id=workspace_id,
        discovery_event_id=event.id,
        requested_by_user_id=user_id,
        parent_job_id=payload.parent_job_id,
        status="queued",
        focus_prompt=payload.focus_prompt,
        model_name=payload.model_name,
        tools_used=[],
        max_steps=len(RESEARCH_TOOLS),
        steps_taken=0,
        max_tokens=8192,
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
        estimated_cost_usd=0.0,
        duration_ms=0,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def enqueue_followup_research_job(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    parent_job_id: uuid.UUID,
    payload: FollowUpResearchRequest,
) -> ResearchJob:
    """Create a follow-up ResearchJob linked to an existing research job."""
    parent = db.scalar(
        select(ResearchJob).where(
            ResearchJob.id == parent_job_id,
            ResearchJob.workspace_id == workspace_id,
        )
    )
    if parent is None:
        raise NotFoundError("Research job not found in this workspace")

    return enqueue_research_job(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        payload=ResearchRequest(
            discovery_event_id=parent.discovery_event_id,
            focus_prompt=payload.focus_prompt,
            parent_job_id=parent.id,
            model_name=payload.model_name,
        ),
    )


def run_research_job_inline(
    job_id: uuid.UUID,
    *,
    bind: Engine | Connection | None = None,
) -> None:
    """Execute a research job in a fresh database session (for test/fallback background tasks)."""
    if bind is not None:
        factory = sessionmaker(bind=bind, autoflush=False, autocommit=False, expire_on_commit=False)
    else:
        factory = get_session_factory()
    with factory() as db:
        execute_research_job(db, job_id=job_id)


def dispatch_research_job(
    job_id: uuid.UUID,
    *,
    background_tasks: BackgroundTasks | None = None,
    settings: Settings | None = None,
    bind: Engine | Connection | None = None,
) -> None:
    """Dispatch a committed ResearchJob to Celery worker or background task runner."""
    cfg = settings or get_settings()
    if cfg.environment == "test":
        if background_tasks is not None:
            background_tasks.add_task(run_research_job_inline, job_id, bind=bind)
        return

    try:
        from app.workers.tasks import run_research_job

        run_research_job.delay(job_id=str(job_id))
    except Exception:
        logger.warning(
            "research_job_celery_dispatch_failed_falling_back_to_background",
            extra={"job_id": str(job_id)},
        )
        if background_tasks is not None:
            background_tasks.add_task(run_research_job_inline, job_id, bind=bind)


def _extract_architecture_detail(texts: list[str]) -> str | None:
    """Extract architecture notes only when explicitly mentioned in verified source texts."""
    keywords = ("architecture", "pipeline", "layer", "transformer", "protocol", "runtime", "api")
    matched = [
        line.strip()
        for text in texts
        for line in text.split(".")
        if any(kw in line.lower() for kw in keywords) and len(line.strip()) > 15
    ]
    if not matched:
        return None
    return ". ".join(matched[:2]) + "."


def _build_source_entry(
    idx: int,
    attr: EventAttribution,
    article: NormalizedArticle | None,
    event: DiscoveryEvent,
) -> tuple[dict[str, Any], dict[str, Any], str | None]:
    title = article.title if article is not None else event.title
    url = attr.source_url or (article.canonical_url if article is not None else None)
    published_at = attr.published_at or (article.published_at if article is not None else None)
    excerpt = (
        (article.content_text or event.summary)[:280]
        if article is not None
        else event.summary[:280]
    )
    content_text = article.content_text if article is not None and article.content_text else None

    src_type = "primary_announcement" if idx == 0 else "supporting_source"
    if url and ("docs" in url.lower() or "github" in url.lower()):
        src_type = "documentation"

    v_status = (
        attr.verification_status
        if attr.verification_status in {"verified", "partially_verified", "unverified"}
        else "partially_verified"
    )
    src_entry = {
        "title": title,
        "url": url,
        "publisher": attr.publisher,
        "published_at": _serialize_dt(published_at),
        "source_type": src_type,
        "verification_status": v_status,
    }
    citation = {
        "source_title": title,
        "source_url": url,
        "publisher": attr.publisher,
        "published_at": _serialize_dt(published_at),
        "excerpt": excerpt or event.title,
    }
    return src_entry, citation, content_text


def _collect_sources(
    event: DiscoveryEvent,
    attributions: list[EventAttribution],
    articles_by_id: dict[uuid.UUID, NormalizedArticle],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, list[str]]:
    sources: list[dict[str, Any]] = []
    source_texts: list[str] = []
    primary_citation: dict[str, Any] | None = None

    for idx, attr in enumerate(attributions):
        src_entry, citation, content_text = _build_source_entry(
            idx, attr, articles_by_id.get(attr.article_id), event
        )
        sources.append(src_entry)
        if content_text:
            source_texts.append(content_text)
        if primary_citation is None:
            primary_citation = citation

    if not sources:
        # Event exists without attributions; record what we have without fabricating URLs/dates
        sources.append(
            {
                "title": event.title,
                "url": None,
                "publisher": None,
                "published_at": _serialize_dt(event.earliest_published_at),
                "source_type": "primary_announcement",
                "verification_status": "partially_verified",
            }
        )
        primary_citation = {
            "source_title": event.title,
            "source_url": None,
            "publisher": None,
            "published_at": _serialize_dt(event.earliest_published_at),
            "excerpt": (event.summary or event.title)[:280],
        }

    if event.summary:
        source_texts.append(event.summary)

    return sources, primary_citation, source_texts


def _build_initial_claims(
    event: DiscoveryEvent,
    sources: list[dict[str, Any]],
    primary_citation: dict[str, Any] | None,
    focus_prompt: str | None,
) -> list[dict[str, Any]]:
    has_multiple_sources = len(sources) >= 2
    verified_status = (
        "verified"
        if (has_multiple_sources or sources[0]["verification_status"] == "verified")
        else "partially_verified"
    )
    pub_date_note = (
        f"Published at {_serialize_dt(event.earliest_published_at)}."
        if event.earliest_published_at is not None
        else "Publication timestamp not provided by upstream source."
    )
    citations = [primary_citation] if primary_citation else []

    claims: list[dict[str, Any]] = [
        {
            "id": "claim-1",
            "section": "what_happened",
            "statement": (
                f"{event.title}: {event.summary or 'Announcement recorded in workspace feed.'}"
            ),
            "claim_type": "verified_fact",
            "verification_status": verified_status,
            "citations": citations,
            "confidence_note": f"Backed by {len(sources)} source attribution(s). {pub_date_note}",
        },
        {
            "id": "claim-2",
            "section": "why_it_matters",
            "statement": (
                f"Within {event.primary_category}, this discovery scores "
                f"{event.importance_score:.1f} importance and {event.trending_score:.1f} trending "
                "based on workspace signal weighting."
            ),
            "claim_type": "interpretation",
            "verification_status": "partially_verified",
            "citations": citations,
            "confidence_note": "Analytical interpretation derived from workspace scoring signals.",
        },
    ]
    if focus_prompt:
        claims.append(
            {
                "id": "claim-3",
                "section": "how_it_works",
                "statement": f"Targeted follow-up analysis for: {focus_prompt}",
                "claim_type": "interpretation",
                "verification_status": "partially_verified",
                "citations": citations,
                "confidence_note": "Focused synthesis constrained to available workspace sources.",
            }
        )
    return claims


def _append_uncertain_claims(
    claims: list[dict[str, Any]],
    has_multiple_sources: bool,
    source_texts: list[str],
) -> list[dict[str, Any]]:
    unverified_claims: list[dict[str, Any]] = []
    if not has_multiple_sources:
        unverified_item = {
            "id": f"claim-{len(claims) + 1}",
            "section": "unverified_claims",
            "statement": (
                "Independent third-party corroboration and production benchmark metrics "
                "are not yet confirmed across multiple independent sources."
            ),
            "claim_type": "uncertain",
            "verification_status": "unverified",
            "citations": [],
            "confidence_note": (
                "Single-source announcement; do not present uncorroborated claims "
                "as confirmed facts."
            ),
        }
        claims.append(unverified_item)
        unverified_claims.append(unverified_item)

    if _extract_architecture_detail(source_texts) is None:
        arch_uncertain = {
            "id": f"claim-{len(claims) + 1}",
            "section": "architecture",
            "statement": (
                "Detailed internal system architecture is not disclosed in the collected sources."
            ),
            "claim_type": "uncertain",
            "verification_status": "unverified",
            "citations": [],
            "confidence_note": "Omitted rather than fabricated per verification policy.",
        }
        claims.append(arch_uncertain)
        unverified_claims.append(arch_uncertain)

    return unverified_claims


def _build_sources_and_claims(
    event: DiscoveryEvent,
    attributions: list[EventAttribution],
    articles_by_id: dict[uuid.UUID, NormalizedArticle],
    focus_prompt: str | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    sources, primary_citation, source_texts = _collect_sources(event, attributions, articles_by_id)
    claims = _build_initial_claims(event, sources, primary_citation, focus_prompt)
    unverified_claims = _append_uncertain_claims(claims, len(sources) >= 2, source_texts)
    return sources, claims, unverified_claims, source_texts


def _load_research_context(
    db: Session,
    job: ResearchJob,
) -> tuple[DiscoveryEvent, dict[uuid.UUID, NormalizedArticle], list[DiscoveryEvent]]:
    event = db.scalar(
        select(DiscoveryEvent)
        .options(selectinload(DiscoveryEvent.attributions))
        .where(
            DiscoveryEvent.id == job.discovery_event_id,
            DiscoveryEvent.workspace_id == job.workspace_id,
        )
    )
    if event is None:
        raise ValueError("Discovery event not found for research job")

    article_ids = [a.article_id for a in event.attributions]
    if event.primary_article_id is not None and event.primary_article_id not in article_ids:
        article_ids.append(event.primary_article_id)

    articles_by_id: dict[uuid.UUID, NormalizedArticle] = {}
    if article_ids:
        articles = db.scalars(
            select(NormalizedArticle).where(NormalizedArticle.id.in_(article_ids))
        ).all()
        articles_by_id = {a.id: a for a in articles}

    related_events = list(
        db.scalars(
            select(DiscoveryEvent)
            .where(
                DiscoveryEvent.workspace_id == job.workspace_id,
                DiscoveryEvent.id != event.id,
            )
            .order_by(DiscoveryEvent.importance_score.desc())
            .limit(3)
        ).all()
    )
    return event, articles_by_id, related_events


def _persist_research_report(
    db: Session,
    job: ResearchJob,
    event: DiscoveryEvent,
    payload: dict[str, Any],
) -> ResearchReport:
    sources = payload["sources"]
    claims = payload["claims"]
    unverified_claims = payload["unverified_claims"]

    report = ResearchReport(
        workspace_id=job.workspace_id,
        research_job_id=job.id,
        discovery_event_id=event.id,
        title=payload["title"],
        overview=payload["overview"],
        what_happened=payload["what_happened"],
        why_it_matters=payload["why_it_matters"],
        how_it_works=payload["how_it_works"],
        architecture=payload["architecture"],
        features=payload["features"],
        advantages=payload["advantages"],
        limitations=payload["limitations"],
        use_cases=payload["use_cases"],
        comparisons=payload["comparisons"],
        developer_opportunities=payload["developer_opportunities"],
        sources=sources,
        claims=claims,
        unverified_claims=unverified_claims,
    )
    db.add(report)
    db.flush()

    source_ids: list[str] = []
    snippet = event.summary[:280] if event.summary else ""
    for src in sources:
        v_status = src.get("verification_status") or "unverified"
        src_row = ResearchSource(
            workspace_id=job.workspace_id,
            research_report_id=report.id,
            research_job_id=job.id,
            discovery_event_id=event.id,
            url=src.get("url") or "",
            title=src.get("title") or "",
            publisher=src.get("publisher") or "",
            source_type=src.get("source_type") or "reference",
            verification_status=v_status,
            credibility_score=0.9 if v_status == "verified" else 0.5,
            snippet=snippet,
            published_at=None,
        )
        db.add(src_row)
        db.flush()
        source_ids.append(str(src_row.id))

    for claim in claims:
        claim_status = claim.get("verification_status") or "unverified"
        db.add(
            ResearchClaim(
                workspace_id=job.workspace_id,
                research_report_id=report.id,
                research_job_id=job.id,
                discovery_event_id=event.id,
                claim_text=claim.get("statement") or "",
                verification_status=claim_status,
                confidence=0.9 if claim_status == "verified" else 0.5,
                supporting_source_ids=source_ids if claim.get("citations") else [],
                evidence_summary=claim.get("confidence_note") or "",
                is_verified=claim_status == "verified",
            )
        )
    return report


def _finalize_research_job_success(
    db: Session,
    job: ResearchJob,
    event: DiscoveryEvent,
    report: ResearchReport,
    graph_state: dict[str, Any],
    started_at: datetime,
    t0: float,
) -> ResearchJob:
    payload = graph_state["report_payload"]
    input_tokens = int(graph_state.get("input_tokens") or 0)
    output_tokens = int(graph_state.get("output_tokens") or 0)
    total_tokens = int(graph_state.get("total_tokens") or (input_tokens + output_tokens))
    cost_usd = float(graph_state.get("estimated_cost_usd") or 0.0)
    tools_used = list(graph_state.get("tools_used") or RESEARCH_TOOLS)
    steps_taken = int(graph_state.get("steps_taken") or len(tools_used))
    model_used = str(graph_state.get("model_used") or job.model_name)
    provider_name = str(graph_state.get("provider_name") or "internal")
    completed_at = datetime.now(UTC)
    duration_ms = max(1, int((time.monotonic() - t0) * 1000))

    agent_run = AgentRun(
        workspace_id=job.workspace_id,
        discovery_event_id=event.id,
        agent_name="research_agent",
        status="completed",
        model_name=model_used,
        input_payload={"research_job_id": str(job.id), "focus_prompt": job.focus_prompt},
        output_payload={
            "report_id": str(report.id),
            "claims_count": len(payload["claims"]),
            "unverified_claims_count": len(payload["unverified_claims"]),
        },
        tools_used=tools_used,
        max_steps=job.max_steps,
        steps_taken=steps_taken,
        max_tokens=job.max_tokens,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        timeout_seconds=120,
        duration_ms=duration_ms,
        estimated_cost_usd=cost_usd,
        started_at=started_at,
        completed_at=completed_at,
    )
    db.add(agent_run)
    db.flush()

    job.agent_run_id = agent_run.id
    job.status = "completed"
    job.model_name = model_used
    job.tools_used = tools_used
    job.steps_taken = steps_taken
    job.input_tokens = input_tokens
    job.output_tokens = output_tokens
    job.total_tokens = total_tokens
    job.estimated_cost_usd = cost_usd
    job.duration_ms = duration_ms
    job.completed_at = completed_at

    record_provider_usage(
        db,
        workspace_id=job.workspace_id,
        research_job_id=job.id,
        agent_run_id=agent_run.id,
        agent_name="research_agent",
        provider=provider_name,
        model_name=model_used,
        status="completed",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_cost_usd=cost_usd,
        retries=int(graph_state.get("retries") or 0),
        failures=int(graph_state.get("failures") or 0),
        fallback_used=bool(graph_state.get("fallback_used") or False),
        duration_ms=duration_ms,
        metadata_json={
            "attempts": list(graph_state.get("attempts") or []),
            "tools_used": tools_used,
        },
        commit=False,
    )

    op_type = "research_followup" if job.parent_job_id is not None else "research_report"
    record_ai_usage(
        db,
        workspace_id=job.workspace_id,
        user_id=job.requested_by_user_id,
        operation_type=op_type,
        resource_id=str(job.id),
        model_name=model_used,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        credits_charged=OPERATION_CREDIT_COSTS[op_type],
        estimated_cost_usd=cost_usd,
        commit=False,
    )
    from app.modules.notifications.service import emit_notification

    topic_label = event.title or job.focus_prompt or "Research"
    emit_notification(
        db,
        event_type="research_completed",
        title=f"Research completed: {topic_label[:120]}",
        message="Your AI deep research report is ready with verified claims and sources.",
        user_id=job.requested_by_user_id,
        workspace_id=job.workspace_id,
        action_url="/research",
        metadata={"job_id": str(job.id), "topic": topic_label},
        commit=False,
    )
    db.commit()
    db.refresh(job)
    return job


def _record_research_job_failure(
    db: Session,
    job_id: uuid.UUID,
    exc: Exception,
    t0: float,
) -> ResearchJob | None:
    db.rollback()
    failed_job = db.scalar(select(ResearchJob).where(ResearchJob.id == job_id))
    if failed_job is None:
        return None
    duration_ms = max(1, int((time.monotonic() - t0) * 1000))
    failed_job.status = "failed"
    failed_job.error_message = str(exc)
    failed_job.completed_at = datetime.now(UTC)
    failed_job.duration_ms = duration_ms
    record_provider_usage(
        db,
        workspace_id=failed_job.workspace_id,
        research_job_id=failed_job.id,
        agent_name="research_agent",
        provider="openrouter",
        model_name=failed_job.model_name,
        status="failed",
        retries=0,
        failures=1,
        duration_ms=duration_ms,
        error_message=str(exc),
        commit=False,
    )
    db.commit()
    db.refresh(failed_job)
    return failed_job


def execute_research_job(db: Session, *, job_id: uuid.UUID) -> ResearchJob | None:
    """Execute the Research Agent pipeline for a queued ResearchJob."""
    job = db.scalar(
        select(ResearchJob)
        .options(selectinload(ResearchJob.report))
        .where(ResearchJob.id == job_id)
    )
    if job is None:
        return None
    if job.status in {"completed", "cancelled"} and (
        job.report is not None or job.status == "cancelled"
    ):
        return job

    started_at = datetime.now(UTC)
    t0 = time.monotonic()
    job.status = "running"
    job.started_at = started_at
    job.error_message = None
    db.commit()

    try:
        event, articles_by_id, related_events = _load_research_context(db, job)
        graph_state = run_research_graph(
            event=event,
            attributions=list(event.attributions),
            articles_by_id=articles_by_id,
            related_events=related_events,
            focus_prompt=job.focus_prompt,
            model_name=job.model_name,
        )
        report = _persist_research_report(db, job, event, graph_state["report_payload"])
        return _finalize_research_job_success(db, job, event, report, graph_state, started_at, t0)
    except Exception as exc:
        return _record_research_job_failure(db, job_id, exc, t0)


def list_research_jobs(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    discovery_event_id: uuid.UUID | None = None,
    limit: int = 25,
) -> list[ResearchJobStatusResponse]:
    """List research jobs in the active workspace ordered newest first."""
    stmt = (
        select(ResearchJob)
        .options(selectinload(ResearchJob.report))
        .where(ResearchJob.workspace_id == workspace_id)
    )
    if discovery_event_id is not None:
        stmt = stmt.where(ResearchJob.discovery_event_id == discovery_event_id)
    jobs = db.scalars(stmt.order_by(ResearchJob.created_at.desc()).limit(limit)).all()
    return [_to_job_status_response(job) for job in jobs]


def get_research_job_status(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ResearchJobStatusResponse:
    """Return observability status for a single research job in the active workspace."""
    job = db.scalar(
        select(ResearchJob)
        .options(selectinload(ResearchJob.report))
        .where(
            ResearchJob.id == job_id,
            ResearchJob.workspace_id == workspace_id,
        )
    )
    if job is None:
        raise NotFoundError("Research job not found")
    return _to_job_status_response(job)


def get_research_report(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ResearchReportResponse:
    """Return the completed structured report for a research job."""
    job = db.scalar(
        select(ResearchJob)
        .options(selectinload(ResearchJob.report))
        .where(
            ResearchJob.id == job_id,
            ResearchJob.workspace_id == workspace_id,
        )
    )
    if job is None:
        raise NotFoundError("Research job not found")
    if job.report is None:
        raise ConflictError(f"Research report is not ready (job status: {job.status})")
    return ResearchReportResponse.model_validate(job.report)


def approve_research_report(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    job_id: uuid.UUID,
    decision: str = "approved",
    notes: str | None = None,
) -> ResearchReportResponse:
    """Approve, reject, or request changes on a completed research report."""
    job = db.scalar(
        select(ResearchJob)
        .options(selectinload(ResearchJob.report))
        .where(
            ResearchJob.id == job_id,
            ResearchJob.workspace_id == workspace_id,
        )
    )
    if job is None:
        raise NotFoundError("Research job not found")
    if job.report is None:
        raise ConflictError(f"Research report is not ready (job status: {job.status})")

    job.report.approval_status = decision
    job.report.approved_by_user_id = user_id
    job.report.approved_at = datetime.now(UTC)
    job.report.approval_notes = notes
    db.commit()
    db.refresh(job.report)
    return ResearchReportResponse.model_validate(job.report)


def cancel_research_job(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    job_id: uuid.UUID,
) -> ResearchJobStatusResponse:
    """Cancel a queued or running research job."""
    job = db.scalar(
        select(ResearchJob)
        .options(selectinload(ResearchJob.report))
        .where(
            ResearchJob.id == job_id,
            ResearchJob.workspace_id == workspace_id,
        )
    )
    if job is None:
        raise NotFoundError("Research job not found")
    if job.status in {"completed", "failed", "cancelled"}:
        raise ConflictError(f"Cannot cancel research job in status '{job.status}'")

    job.status = "cancelled"
    job.completed_at = datetime.now(UTC)
    job.error_message = "Cancelled by user"
    db.commit()
    db.refresh(job)
    return _to_job_status_response(job)
