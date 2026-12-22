from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import BackgroundTasks
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.core.logging import get_logger
from app.db.session import get_session_factory
from app.modules.jobs.models import BackgroundJob
from app.modules.jobs.service import (
    create_or_get_background_job,
    mark_job_failed,
    mark_job_running,
    mark_job_succeeded,
    mark_job_waiting_approval,
    update_job_progress,
)
from app.modules.orchestration.graph import END, StateGraph
from app.modules.orchestration.models import WorkflowCheckpoint, WorkflowRun
from app.modules.orchestration.registry import (
    DEFAULT_CORE_PIPELINE,
    AgentRegistry,
    default_agent_registry,
)
from app.modules.orchestration.schemas import (
    AgentLimits,
    PipelineStartRequest,
    WorkflowApprovalRequest,
    WorkflowCheckpointResponse,
    WorkflowRunResponse,
)

logger = get_logger(__name__)


def build_pipeline_graph(
    planned_steps: list[str],
    *,
    registry: AgentRegistry | None = None,
    require_publish_approval: bool = True,
):
    """Build a compiled StateGraph dynamically from registered agents without hardcoded branches."""
    reg = registry or default_agent_registry
    graph = StateGraph(reg)
    interrupt_before: set[str] = set()

    for idx, step in enumerate(planned_steps):
        agent = reg.get(step)
        if agent is None:
            raise BadRequestError(f"Unknown pipeline agent '{step}'")
        graph.add_node(step)
        if require_publish_approval and agent.requires_human_approval:
            interrupt_before.add(step)
        if idx == 0:
            graph.set_entry_point(step)
        else:
            graph.add_edge(planned_steps[idx - 1], step)

    if planned_steps:
        graph.add_edge(planned_steps[-1], END)

    return graph.compile(interrupt_before=interrupt_before)


def _compute_planned_steps(extra_agents: list[str], registry: AgentRegistry) -> list[str]:
    steps = list(DEFAULT_CORE_PIPELINE)
    for extra in extra_agents:
        if not registry.has(extra):
            raise BadRequestError(f"Unknown extra agent '{extra}'")
        if extra not in steps:
            # Insert extensible agents before publishing so publishing remains the final gate
            pub_idx = steps.index("publishing") if "publishing" in steps else len(steps)
            steps.insert(pub_idx, extra)
    return steps


def _run_workflow_inline(workflow_run_id: uuid.UUID, *, bind=None) -> None:
    session_factory: sessionmaker[Session] = (
        sessionmaker(bind=bind, autoflush=False, autocommit=False)
        if bind is not None
        else get_session_factory()
    )
    with session_factory() as db:
        execute_workflow_run(db, workflow_run_id=workflow_run_id)
        db.commit()


def _dispatch_workflow_execution(
    db: Session,
    *,
    workflow_run_id: uuid.UUID,
    background_tasks: BackgroundTasks | None = None,
) -> None:
    bind = db.get_bind()
    is_sqlite = bind is not None and bind.dialect.name == "sqlite"
    if is_sqlite and background_tasks is not None:
        background_tasks.add_task(_run_workflow_inline, workflow_run_id, bind=bind)
        return

    try:
        from app.workers.tasks import run_orchestration_workflow_task

        run_orchestration_workflow_task.delay(workflow_run_id=str(workflow_run_id))
    except Exception:
        logger.warning(
            "celery_dispatch_unavailable_falling_back_to_background_task",
            extra={"workflow_run_id": str(workflow_run_id)},
        )
        if background_tasks is not None:
            background_tasks.add_task(_run_workflow_inline, workflow_run_id, bind=bind)


def start_workflow_run(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    payload: PipelineStartRequest,
    idempotency_key: str | None = None,
    background_tasks: BackgroundTasks | None = None,
    registry: AgentRegistry | None = None,
) -> tuple[WorkflowRun, bool]:
    """Create an idempotent workflow + background job and dispatch non-blocking execution."""
    reg = registry or default_agent_registry
    effective_key = idempotency_key or payload.idempotency_key

    if effective_key:
        existing = db.scalar(
            select(WorkflowRun).where(
                WorkflowRun.workspace_id == workspace_id,
                WorkflowRun.idempotency_key == effective_key,
            )
        )
        if existing is not None:
            return existing, False

    planned_steps = _compute_planned_steps(payload.extra_agents, reg)
    job, _ = create_or_get_background_job(
        db,
        workspace_id=workspace_id,
        job_type="orchestration_pipeline",
        agent_name="langgraph_orchestrator",
        idempotency_key=f"wf:{effective_key}" if effective_key else None,
        model_name=payload.model_name,
        provider_name=payload.provider_name,
        max_retries=payload.limits.max_retries,
        input_payload={"topic": payload.topic, "planned_steps": planned_steps},
    )

    workflow = WorkflowRun(
        workspace_id=workspace_id,
        initiated_by_user_id=user_id,
        background_job_id=job.id,
        pipeline_name="content_pipeline",
        status="pending",
        current_step=planned_steps[0] if planned_steps else None,
        planned_steps=planned_steps,
        completed_steps=[],
        require_publish_approval=payload.require_publish_approval,
        approval_status="not_required" if not payload.require_publish_approval else "pending",
        idempotency_key=effective_key,
        model_name=payload.model_name,
        provider_name=payload.provider_name,
        state_json={
            "topic": payload.topic,
            "discovery_event_id": (
                str(payload.discovery_event_id) if payload.discovery_event_id else None
            ),
            "target_platforms": payload.target_platforms,
            "limits": payload.limits.model_dump(),
        },
    )
    try:
        with db.begin_nested():
            db.add(workflow)
            db.flush()
    except IntegrityError:
        if effective_key:
            existing = db.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.workspace_id == workspace_id,
                    WorkflowRun.idempotency_key == effective_key,
                )
            )
            if existing is not None:
                return existing, False
        raise

    db.commit()
    db.refresh(workflow)
    _dispatch_workflow_execution(
        db,
        workflow_run_id=workflow.id,
        background_tasks=background_tasks,
    )
    return workflow, True


def execute_workflow_run(
    db: Session,
    *,
    workflow_run_id: uuid.UUID,
    registry: AgentRegistry | None = None,
    bypass_interrupt_step: str | None = None,
) -> WorkflowRun | None:
    """Execute or resume a workflow run and synchronize BackgroundJob observability."""
    workflow = db.scalar(select(WorkflowRun).where(WorkflowRun.id == workflow_run_id))
    if workflow is None:
        return None

    job = (
        db.scalar(select(BackgroundJob).where(BackgroundJob.id == workflow.background_job_id))
        if workflow.background_job_id
        else None
    )
    if job is not None:
        mark_job_running(db, job, progress_pct=10, progress_message="Executing pipeline")

    raw_limits = (workflow.state_json or {}).get("limits") or {}
    limits = AgentLimits.model_validate(raw_limits)
    compiled = build_pipeline_graph(
        workflow.planned_steps,
        registry=registry,
        require_publish_approval=workflow.require_publish_approval,
    )
    prev_in = workflow.total_input_tokens
    prev_out = workflow.total_output_tokens
    prev_cost = workflow.total_cost_usd

    compiled.run(
        db,
        workflow,
        limits=limits,
        resume_from_step=workflow.current_step,
        bypass_interrupt_step=bypass_interrupt_step,
    )

    if job is not None:
        delta_in = max(0, workflow.total_input_tokens - prev_in)
        delta_out = max(0, workflow.total_output_tokens - prev_out)
        delta_cost = max(0.0, workflow.total_cost_usd - prev_cost)
        total_steps = max(1, len(workflow.planned_steps))
        pct = int((len(workflow.completed_steps) / total_steps) * 100)
        update_job_progress(
            db,
            job,
            progress_pct=pct,
            progress_message=f"Completed {len(workflow.completed_steps)}/{total_steps} steps",
            input_tokens=delta_in,
            output_tokens=delta_out,
            estimated_cost_usd=delta_cost,
            model_name=workflow.model_name,
            provider_name=workflow.provider_name,
        )
        if workflow.status == "waiting_approval":
            mark_job_waiting_approval(
                db,
                job,
                progress_pct=pct,
                output_reference=f"workflow_run:{workflow.id}",
            )
        elif workflow.status == "completed":
            mark_job_succeeded(
                db,
                job,
                output_reference=f"workflow_run:{workflow.id}",
                result_payload={"completed_steps": workflow.completed_steps},
            )
        elif workflow.status == "failed":
            mark_job_failed(
                db,
                job,
                failure_details=workflow.error_message or "Workflow execution failed",
                output_reference=f"workflow_run:{workflow.id}",
            )

    db.flush()
    return workflow


def approve_or_reject_workflow(
    db: Session,
    *,
    workflow_run_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: WorkflowApprovalRequest,
    background_tasks: BackgroundTasks | None = None,
) -> WorkflowRun:
    """Apply a human-in-the-loop approval or rejection decision before publishing."""
    workflow = db.scalar(
        select(WorkflowRun).where(
            WorkflowRun.id == workflow_run_id,
            WorkflowRun.workspace_id == workspace_id,
        )
    )
    if workflow is None:
        raise NotFoundError("Workflow run not found")
    if workflow.status != "waiting_approval":
        raise ConflictError(f"Workflow run is '{workflow.status}', expected 'waiting_approval'")

    now = datetime.now(UTC)
    workflow.approved_by_user_id = user_id
    workflow.approved_at = now
    workflow.approval_comment = payload.comment

    if payload.decision == "reject":
        workflow.approval_status = "rejected"
        workflow.status = "rejected"
        workflow.completed_at = now
        if workflow.background_job_id:
            job = db.scalar(
                select(BackgroundJob).where(BackgroundJob.id == workflow.background_job_id)
            )
            if job is not None:
                mark_job_succeeded(
                    db,
                    job,
                    output_reference=f"workflow_run:{workflow.id}",
                    progress_message="Rejected at human-in-the-loop approval checkpoint",
                    result_payload={"decision": "rejected"},
                )
        db.commit()
        db.refresh(workflow)
        return workflow

    workflow.approval_status = "approved"
    workflow.status = "running"
    db.commit()
    db.refresh(workflow)
    _dispatch_workflow_execution(
        db,
        workflow_run_id=workflow.id,
        background_tasks=background_tasks,
    )
    return workflow


def recover_workflow_run(
    db: Session,
    *,
    workflow_run_id: uuid.UUID,
    workspace_id: uuid.UUID,
    background_tasks: BackgroundTasks | None = None,
) -> WorkflowRun:
    """Recover a failed workflow run from its last persisted checkpoint."""
    workflow = db.scalar(
        select(WorkflowRun).where(
            WorkflowRun.id == workflow_run_id,
            WorkflowRun.workspace_id == workspace_id,
        )
    )
    if workflow is None:
        raise NotFoundError("Workflow run not found")
    if workflow.status != "failed":
        raise ConflictError(f"Only failed workflows can be recovered (current: {workflow.status})")

    workflow.current_step = workflow.failed_step or workflow.current_step
    workflow.status = "running"
    workflow.error_message = None
    workflow.failed_step = None
    if workflow.background_job_id:
        job = db.scalar(select(BackgroundJob).where(BackgroundJob.id == workflow.background_job_id))
        if job is not None:
            job.retry_count += 1
            job.state = "retrying"
    db.commit()
    db.refresh(workflow)

    _dispatch_workflow_execution(
        db,
        workflow_run_id=workflow.id,
        background_tasks=background_tasks,
    )
    return workflow


def serialize_workflow_run(db: Session, workflow: WorkflowRun) -> WorkflowRunResponse:
    checkpoints = list(
        db.scalars(
            select(WorkflowCheckpoint)
            .where(WorkflowCheckpoint.workflow_run_id == workflow.id)
            .order_by(WorkflowCheckpoint.step_index.asc(), WorkflowCheckpoint.created_at.asc())
        ).all()
    )
    resp = WorkflowRunResponse.model_validate(workflow)
    resp.checkpoints = [WorkflowCheckpointResponse.model_validate(cp) for cp in checkpoints]
    return resp


def get_workflow_run(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    workflow_run_id: uuid.UUID,
) -> WorkflowRunResponse:
    workflow = db.scalar(
        select(WorkflowRun).where(
            WorkflowRun.id == workflow_run_id,
            WorkflowRun.workspace_id == workspace_id,
        )
    )
    if workflow is None:
        raise NotFoundError("Workflow run not found")
    return serialize_workflow_run(db, workflow)


def list_workflow_runs(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    status: str | None = None,
    limit: int = 50,
) -> tuple[list[WorkflowRunResponse], int]:
    filters = [WorkflowRun.workspace_id == workspace_id]
    if status:
        filters.append(WorkflowRun.status == status)
    total = db.scalar(select(func.count(WorkflowRun.id)).where(*filters)) or 0
    rows = list(
        db.scalars(
            select(WorkflowRun).where(*filters).order_by(WorkflowRun.created_at.desc()).limit(limit)
        ).all()
    )
    return [serialize_workflow_run(db, row) for row in rows], int(total)
