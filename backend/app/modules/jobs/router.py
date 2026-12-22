from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext
from app.modules.jobs.schemas import BackgroundJobListResponse, BackgroundJobResponse
from app.modules.jobs.service import get_background_job, list_background_jobs

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])


@router.get("", response_model=BackgroundJobListResponse)
def list_jobs_endpoint(
    ctx: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    state: str | None = Query(default=None),
    agent_name: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> BackgroundJobListResponse:
    """List background jobs for the active workspace with observability metadata."""
    items, total = list_background_jobs(
        db,
        workspace_id=ctx.workspace_id,
        state=state,
        agent_name=agent_name,
        limit=limit,
    )
    return BackgroundJobListResponse(
        items=[BackgroundJobResponse.model_validate(item) for item in items],
        total=total,
    )


@router.get("/{job_id}", response_model=BackgroundJobResponse)
def get_job_endpoint(
    job_id: uuid.UUID,
    ctx: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> BackgroundJobResponse:
    """Retrieve detailed observability status for a specific background job."""
    job = get_background_job(db, workspace_id=ctx.workspace_id, job_id=job_id)
    return BackgroundJobResponse.model_validate(job)
