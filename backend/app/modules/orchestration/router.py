from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext
from app.modules.orchestration.registry import default_agent_registry
from app.modules.orchestration.schemas import (
    PipelineStartRequest,
    RegisteredAgentInfo,
    WorkflowApprovalRequest,
    WorkflowRunListResponse,
    WorkflowRunResponse,
)
from app.modules.orchestration.service import (
    approve_or_reject_workflow,
    get_workflow_run,
    list_workflow_runs,
    recover_workflow_run,
    serialize_workflow_run,
    start_workflow_run,
)

router = APIRouter(prefix="/api/v1/orchestration", tags=["orchestration"])


@router.get("/agents", response_model=list[RegisteredAgentInfo])
def list_registered_agents(
    _ctx: Annotated[AuthContext, Depends(get_workspace_context)],
) -> list[RegisteredAgentInfo]:
    """List all extensible agents currently registered in the orchestration registry."""
    return default_agent_registry.list_agents()


@router.post(
    "/workflows",
    response_model=WorkflowRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_workflow_endpoint(
    payload: PipelineStartRequest,
    background_tasks: BackgroundTasks,
    ctx: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key_header: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> WorkflowRunResponse:
    """Start an idempotent, non-blocking LangGraph pipeline run."""
    workflow, _ = start_workflow_run(
        db,
        workspace_id=ctx.workspace_id,
        user_id=ctx.user_id,
        payload=payload,
        idempotency_key=idempotency_key_header,
        background_tasks=background_tasks,
    )
    return serialize_workflow_run(db, workflow)


@router.get("/workflows", response_model=WorkflowRunListResponse)
def list_workflows_endpoint(
    ctx: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
) -> WorkflowRunListResponse:
    """List orchestration workflow runs for the active workspace."""
    items, total = list_workflow_runs(
        db,
        workspace_id=ctx.workspace_id,
        status=status_filter,
        limit=limit,
    )
    return WorkflowRunListResponse(items=items, total=total)


@router.get("/workflows/{workflow_id}", response_model=WorkflowRunResponse)
def get_workflow_endpoint(
    workflow_id: uuid.UUID,
    ctx: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkflowRunResponse:
    """Retrieve a workflow run and its persisted checkpoints."""
    return get_workflow_run(db, workspace_id=ctx.workspace_id, workflow_run_id=workflow_id)


@router.post("/workflows/{workflow_id}/approval", response_model=WorkflowRunResponse)
def approve_workflow_endpoint(
    workflow_id: uuid.UUID,
    payload: WorkflowApprovalRequest,
    background_tasks: BackgroundTasks,
    ctx: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkflowRunResponse:
    """Approve or reject a workflow paused at the human-in-the-loop publishing checkpoint."""
    workflow = approve_or_reject_workflow(
        db,
        workflow_run_id=workflow_id,
        workspace_id=ctx.workspace_id,
        user_id=ctx.user_id,
        payload=payload,
        background_tasks=background_tasks,
    )
    return serialize_workflow_run(db, workflow)


@router.post("/workflows/{workflow_id}/recover", response_model=WorkflowRunResponse)
def recover_workflow_endpoint(
    workflow_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    ctx: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkflowRunResponse:
    """Recover a failed workflow run from its last persisted checkpoint."""
    workflow = recover_workflow_run(
        db,
        workflow_run_id=workflow_id,
        workspace_id=ctx.workspace_id,
        background_tasks=background_tasks,
    )
    return serialize_workflow_run(db, workflow)
