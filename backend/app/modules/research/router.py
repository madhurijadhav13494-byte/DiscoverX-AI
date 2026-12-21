from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext
from app.modules.research.schemas import (
    FollowUpResearchRequest,
    ResearchJobStatusResponse,
    ResearchReportResponse,
    ResearchRequest,
)
from app.modules.research.service import (
    dispatch_research_job,
    enqueue_followup_research_job,
    enqueue_research_job,
    get_research_job_status,
    get_research_report,
    list_research_jobs,
)

router = APIRouter(prefix="/api/v1/research", tags=["research"])


@router.post(
    "",
    response_model=ResearchJobStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_research_endpoint(
    payload: ResearchRequest,
    background_tasks: BackgroundTasks,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ResearchJobStatusResponse:
    """Queue a non-blocking background research job for a selected discovery."""
    job = enqueue_research_job(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        payload=payload,
    )
    dispatch_research_job(
        job.id,
        background_tasks=background_tasks,
        settings=settings,
        bind=db.get_bind(),
    )
    return get_research_job_status(
        db,
        workspace_id=context.workspace_id,
        job_id=job.id,
    )


@router.get("", response_model=list[ResearchJobStatusResponse])
def list_research_jobs_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    discovery_event_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[ResearchJobStatusResponse]:
    """List research jobs in the active workspace."""
    return list_research_jobs(
        db,
        workspace_id=context.workspace_id,
        discovery_event_id=discovery_event_id,
        limit=limit,
    )


@router.get("/{job_id}/status", response_model=ResearchJobStatusResponse)
def get_research_job_status_endpoint(
    job_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> ResearchJobStatusResponse:
    """Return status, timestamps, model, token usage, cost, and error details for a job."""
    return get_research_job_status(
        db,
        workspace_id=context.workspace_id,
        job_id=job_id,
    )


@router.get("/{job_id}/report", response_model=ResearchReportResponse)
def get_research_report_endpoint(
    job_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> ResearchReportResponse:
    """Return the structured research report with citations and verification statuses."""
    return get_research_report(
        db,
        workspace_id=context.workspace_id,
        job_id=job_id,
    )


@router.post(
    "/{job_id}/follow-up",
    response_model=ResearchJobStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_followup_research_endpoint(
    job_id: uuid.UUID,
    payload: FollowUpResearchRequest,
    background_tasks: BackgroundTasks,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ResearchJobStatusResponse:
    """Request additional follow-up research on a completed or existing research job."""
    job = enqueue_followup_research_job(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        parent_job_id=job_id,
        payload=payload,
    )
    dispatch_research_job(
        job.id,
        background_tasks=background_tasks,
        settings=settings,
        bind=db.get_bind(),
    )
    return get_research_job_status(
        db,
        workspace_id=context.workspace_id,
        job_id=job.id,
    )
