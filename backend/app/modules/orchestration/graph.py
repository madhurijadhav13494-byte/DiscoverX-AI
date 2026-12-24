from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.modules.discoveries.models import AgentRun
from app.modules.orchestration.models import WorkflowCheckpoint, WorkflowRun
from app.modules.orchestration.registry import AgentRegistry
from app.modules.orchestration.schemas import AgentExecutionContext, AgentLimits, AgentStepResult

logger = get_logger(__name__)

START = "__start__"
END = "__end__"


class StateGraph:
    """LangGraph-compatible typed state graph with DB checkpointing and HITL interrupts."""

    def __init__(self, registry: AgentRegistry) -> None:
        self._registry = registry
        self._nodes: list[str] = []
        self._edges: dict[str, str] = {}
        self._entry_point: str | None = None

    def add_node(self, name: str) -> None:
        if not self._registry.has(name):
            raise ValueError(f"Agent '{name}' is not registered in AgentRegistry")
        if name not in self._nodes:
            self._nodes.append(name)

    def add_edge(self, source: str, target: str) -> None:
        self._edges[source] = target

    def set_entry_point(self, name: str) -> None:
        self._entry_point = name

    def compile(self, *, interrupt_before: set[str] | None = None) -> CompiledStateGraph:
        if self._entry_point is None:
            raise ValueError("StateGraph entry point is not set")
        return CompiledStateGraph(
            registry=self._registry,
            nodes=list(self._nodes),
            edges=dict(self._edges),
            entry_point=self._entry_point,
            interrupt_before=set(interrupt_before or set()),
        )


class CompiledStateGraph:
    """Compiled executable state graph supporting persistence, HITL pause/resume, and recovery."""

    def __init__(
        self,
        *,
        registry: AgentRegistry,
        nodes: list[str],
        edges: dict[str, str],
        entry_point: str,
        interrupt_before: set[str],
    ) -> None:
        self._registry = registry
        self._nodes = nodes
        self._edges = edges
        self._entry_point = entry_point
        self._interrupt_before = interrupt_before

    def _should_interrupt(
        self,
        workflow: WorkflowRun,
        current: str,
        bypass_interrupt_step: str | None,
    ) -> bool:
        return (
            current in self._interrupt_before
            and workflow.require_publish_approval
            and workflow.approval_status != "approved"
            and current != bypass_interrupt_step
        )

    def _interrupt_for_approval(
        self,
        db: Session,
        workflow: WorkflowRun,
        current: str,
        completed: list[str],
        state: dict[str, Any],
    ) -> WorkflowRun:
        workflow.status = "waiting_approval"
        workflow.current_step = current
        workflow.approval_status = "pending"
        workflow.checkpoint_version += 1
        checkpoint = WorkflowCheckpoint(
            workflow_run_id=workflow.id,
            step_name=current,
            step_index=len(completed),
            status="interrupted",
            state_snapshot=dict(state),
        )
        db.add(checkpoint)
        db.flush()
        logger.info(
            "workflow_interrupted_for_approval",
            extra={"workflow_run_id": str(workflow.id), "step": current},
        )
        return workflow

    def _fail_missing_agent(
        self,
        db: Session,
        workflow: WorkflowRun,
        current: str,
    ) -> WorkflowRun:
        workflow.status = "failed"
        workflow.failed_step = current
        workflow.error_message = f"Registered agent '{current}' not found"
        workflow.completed_at = datetime.now(UTC)
        db.flush()
        return workflow

    def _enforce_step_guardrails(
        self,
        agent: Any,
        current: str,
        result: AgentStepResult,
        limits: AgentLimits,
    ) -> AgentStepResult:
        unapproved = [t for t in result.tools_used if t not in agent.approved_tools]
        if unapproved:
            return AgentStepResult(
                status="failed",
                error_message=f"Agent '{current}' attempted unapproved tools: {unapproved}",
                provider_name=result.provider_name,
                model_name=result.model_name,
            )

        total_step_tokens = result.input_tokens + result.output_tokens
        if total_step_tokens > limits.max_tokens:
            return AgentStepResult(
                status="failed",
                error_message=(
                    f"Agent '{current}' exceeded max_tokens "
                    f"({total_step_tokens} > {limits.max_tokens})"
                ),
                provider_name=result.provider_name,
                model_name=result.model_name,
            )
        return result

    def _execute_agent_step(
        self,
        db: Session,
        workflow: WorkflowRun,
        agent: Any,
        current: str,
        state: dict[str, Any],
        limits: AgentLimits,
    ) -> tuple[AgentStepResult, AgentRun]:
        ctx = AgentExecutionContext(
            workspace_id=workflow.workspace_id,
            workflow_run_id=workflow.id,
            user_id=workflow.initiated_by_user_id,
            provider_name=workflow.provider_name,
            model_name=workflow.model_name,
            limits=limits,
            approved_tools=agent.approved_tools,
        )

        step_started = datetime.now(UTC)
        try:
            result: AgentStepResult = agent.run(db, state, ctx)
        except Exception as exc:
            result = AgentStepResult(
                status="failed",
                error_message=str(exc),
                provider_name=workflow.provider_name,
                model_name=workflow.model_name,
            )

        result = self._enforce_step_guardrails(agent, current, result, limits)

        agent_run = AgentRun(
            workspace_id=workflow.workspace_id,
            discovery_event_id=None,
            agent_name=f"pipeline:{current}",
            status=result.status,
            model_name=result.model_name,
            input_payload={"workflow_run_id": str(workflow.id), "step": current},
            output_payload=result.output_data if result.status == "completed" else None,
            tools_used=result.tools_used,
            max_steps=limits.max_steps,
            steps_taken=len(result.tools_used),
            max_tokens=limits.max_tokens,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            timeout_seconds=int(limits.timeout_seconds),
            duration_ms=result.duration_ms,
            estimated_cost_usd=result.estimated_cost_usd,
            error_message=result.error_message,
            started_at=step_started,
            completed_at=datetime.now(UTC),
        )
        db.add(agent_run)
        db.flush()
        return result, agent_run

    def _record_step_failure(
        self,
        db: Session,
        workflow: WorkflowRun,
        current: str,
        completed: list[str],
        state: dict[str, Any],
        agent_run: AgentRun,
        result: AgentStepResult,
    ) -> WorkflowRun:
        workflow.status = "failed"
        workflow.failed_step = current
        workflow.error_message = result.error_message or f"Step '{current}' failed"
        workflow.checkpoint_version += 1
        checkpoint = WorkflowCheckpoint(
            workflow_run_id=workflow.id,
            step_name=current,
            step_index=len(completed),
            status="failed",
            state_snapshot=dict(state),
            agent_run_id=agent_run.id,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            estimated_cost_usd=result.estimated_cost_usd,
            duration_ms=result.duration_ms,
            error_message=workflow.error_message,
        )
        db.add(checkpoint)
        db.flush()
        logger.warning(
            "workflow_step_failed",
            extra={
                "workflow_run_id": str(workflow.id),
                "step": current,
                "error": workflow.error_message,
            },
        )
        return workflow

    def _record_step_success(
        self,
        db: Session,
        workflow: WorkflowRun,
        current: str,
        completed: list[str],
        state: dict[str, Any],
        agent_run: AgentRun,
        result: AgentStepResult,
    ) -> None:
        state.update(result.output_data)
        if current not in completed:
            completed.append(current)
        workflow.state_json = dict(state)
        workflow.completed_steps = list(completed)
        workflow.total_input_tokens += result.input_tokens
        workflow.total_output_tokens += result.output_tokens
        workflow.total_cost_usd = round(workflow.total_cost_usd + result.estimated_cost_usd, 6)
        workflow.checkpoint_version += 1

        checkpoint = WorkflowCheckpoint(
            workflow_run_id=workflow.id,
            step_name=current,
            step_index=len(completed) - 1,
            status="completed",
            state_snapshot=dict(state),
            agent_run_id=agent_run.id,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            estimated_cost_usd=result.estimated_cost_usd,
            duration_ms=result.duration_ms,
        )
        db.add(checkpoint)
        db.flush()

    def run(
        self,
        db: Session,
        workflow: WorkflowRun,
        *,
        limits: AgentLimits,
        resume_from_step: str | None = None,
        bypass_interrupt_step: str | None = None,
    ) -> WorkflowRun:
        now = datetime.now(UTC)
        if workflow.started_at is None:
            workflow.started_at = now
        workflow.status = "running"
        workflow.error_message = None
        workflow.failed_step = None
        db.flush()

        current = resume_from_step or workflow.current_step or self._entry_point
        state: dict[str, Any] = dict(workflow.state_json or {})
        completed = list(workflow.completed_steps or [])

        while current and current != END:
            if self._should_interrupt(workflow, current, bypass_interrupt_step):
                return self._interrupt_for_approval(db, workflow, current, completed, state)

            agent = self._registry.get(current)
            if agent is None:
                return self._fail_missing_agent(db, workflow, current)

            workflow.current_step = current
            db.flush()

            result, agent_run = self._execute_agent_step(
                db, workflow, agent, current, state, limits
            )
            if result.status == "failed":
                return self._record_step_failure(
                    db, workflow, current, completed, state, agent_run, result
                )

            self._record_step_success(db, workflow, current, completed, state, agent_run, result)
            current = self._edges.get(current, END)

        workflow.status = "completed"
        workflow.current_step = None
        workflow.completed_at = datetime.now(UTC)
        db.flush()
        return workflow
