from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.discovery.nodes import (
    classify_categories_node,
    extract_entities_node,
    score_importance_node,
    score_opportunity_node,
    score_trending_node,
)
from app.agents.discovery.state import DiscoveryGraphState
from app.modules.discoveries.agent import (
    COST_PER_1K_INPUT_TOKENS_USD,
    COST_PER_1K_OUTPUT_TOKENS_USD,
    MODEL_NAME,
    AgentExecutionLimitError,
    _estimate_tokens,
)
from app.modules.discoveries.models import AgentRun, DiscoveryEventHistory
from app.modules.discoveries.schemas import (
    DiscoveryAgentInput,
    DiscoveryAgentLimits,
    DiscoveryAgentOutput,
    DiscoveryScoreBreakdown,
)
from app.modules.discovery.models import DiscoveryScore, EventEntity, TechnologyEntity
from app.modules.sources.models import DiscoveryEvent, EventAttribution

START = "__start__"
END = "__end__"

NodeFn = Callable[[DiscoveryGraphState], DiscoveryGraphState]


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:120] or "entity"


class DiscoveryStateGraph:
    """LangGraph-compatible state graph for the Discovery Agent pipeline."""

    def __init__(self) -> None:
        self._nodes: dict[str, NodeFn] = {}
        self._edges: dict[str, str] = {}
        self._entry_point: str | None = None

    def add_node(self, name: str, fn: NodeFn) -> None:
        self._nodes[name] = fn

    def add_edge(self, source: str, target: str) -> None:
        self._edges[source] = target

    def set_entry_point(self, name: str) -> None:
        self._entry_point = name

    def compile(self) -> CompiledDiscoveryGraph:
        if self._entry_point is None or self._entry_point not in self._nodes:
            raise ValueError("DiscoveryStateGraph entry point is not set or missing")
        return CompiledDiscoveryGraph(
            nodes=dict(self._nodes),
            edges=dict(self._edges),
            entry_point=self._entry_point,
        )


class CompiledDiscoveryGraph:
    """Executable compiled state graph for discovery classification, extraction, and scoring."""

    def __init__(
        self,
        *,
        nodes: dict[str, NodeFn],
        edges: dict[str, str],
        entry_point: str,
    ) -> None:
        self._nodes = nodes
        self._edges = edges
        self._entry_point = entry_point

    def invoke(self, initial_state: DiscoveryGraphState) -> DiscoveryGraphState:
        state: DiscoveryGraphState = dict(initial_state)  # type: ignore[assignment]
        current: str | None = self._entry_point
        visited = 0
        max_hops = len(self._nodes) + 2
        while current is not None and current != END:
            visited += 1
            if visited > max_hops:
                raise AgentExecutionLimitError("Cycle detected in DiscoveryStateGraph")
            node_fn = self._nodes.get(current)
            if node_fn is None:
                raise ValueError(f"Unknown graph node: {current}")
            state = node_fn(state)
            current = self._edges.get(current, END)
        return state


def build_discovery_agent_graph() -> CompiledDiscoveryGraph:
    """Construct and compile the 5-node Discovery Agent LangGraph pipeline."""
    graph = DiscoveryStateGraph()
    graph.add_node("classify_categories", classify_categories_node)
    graph.add_node("extract_entities", extract_entities_node)
    graph.add_node("score_importance", score_importance_node)
    graph.add_node("score_trending", score_trending_node)
    graph.add_node("score_opportunity", score_opportunity_node)

    graph.set_entry_point("classify_categories")
    graph.add_edge("classify_categories", "extract_entities")
    graph.add_edge("extract_entities", "score_importance")
    graph.add_edge("score_importance", "score_trending")
    graph.add_edge("score_trending", "score_opportunity")
    graph.add_edge("score_opportunity", END)
    return graph.compile()


def _persist_normalized_entities_and_scores(
    db: Session,
    *,
    event: DiscoveryEvent,
    output: DiscoveryAgentOutput,
    now: datetime,
) -> None:
    """Persist normalized technology_entities, event_entities, and discovery_scores rows."""
    for entity_name in output.entities:
        slug = _slugify(entity_name)
        entity = db.scalar(select(TechnologyEntity).where(TechnologyEntity.slug == slug))
        if entity is None:
            entity = TechnologyEntity(slug=slug, name=entity_name[:150], entity_type="technology")
            db.add(entity)
            db.flush()
        link = db.scalar(
            select(EventEntity).where(
                EventEntity.discovery_event_id == event.id,
                EventEntity.entity_id == entity.id,
            )
        )
        if link is None:
            db.add(EventEntity(discovery_event_id=event.id, entity_id=entity.id, confidence=1.0))

    score_row = db.scalar(
        select(DiscoveryScore).where(DiscoveryScore.discovery_event_id == event.id)
    )
    if score_row is None:
        score_row = DiscoveryScore(discovery_event_id=event.id)
    score_row.importance_score = output.importance_score
    score_row.trending_score = output.trending_score
    score_row.content_opportunity_score = output.content_opportunity_score
    score_row.importance_breakdown = output.score_breakdown.importance.model_dump(mode="json")
    score_row.trending_breakdown = output.score_breakdown.trending.model_dump(mode="json")
    score_row.opportunity_breakdown = output.score_breakdown.content_opportunity.model_dump(
        mode="json"
    )
    score_row.scored_at = now
    db.add(score_row)


def run_discovery_graph(
    db: Session,
    *,
    event: DiscoveryEvent,
    limits: DiscoveryAgentLimits | None = None,
    record_history: bool = True,
) -> tuple[DiscoveryAgentOutput, AgentRun]:
    """Execute the LangGraph Discovery Agent for a DiscoveryEvent and persist scores/history."""
    cfg_limits = limits or DiscoveryAgentLimits()
    started_at = datetime.now(UTC)
    start_perf = time.perf_counter()

    attrs = list(
        db.scalars(
            select(EventAttribution).where(EventAttribution.discovery_event_id == event.id)
        ).all()
    )
    official_count = sum(1 for a in attrs if a.verification_status == "official")
    verified_count = sum(1 for a in attrs if a.verification_status in {"official", "verified"})

    agent_input = DiscoveryAgentInput(
        event_id=event.id,
        workspace_id=event.workspace_id,
        title=event.title,
        summary=event.summary or "",
        source_count=event.source_count or len({a.source_id for a in attrs}) or 1,
        article_count=event.article_count or len(attrs) or 1,
        official_sources_count=official_count,
        verified_sources_count=verified_count,
        earliest_published_at=event.earliest_published_at,
        latest_published_at=event.latest_published_at,
        existing_categories=list(event.categories or []),
        existing_entities=list(event.entities or []),
    )

    input_json = agent_input.model_dump(mode="json")
    input_tokens = _estimate_tokens(str(input_json))

    run = AgentRun(
        workspace_id=event.workspace_id,
        discovery_event_id=event.id,
        agent_name="discovery_agent_langgraph",
        status="running",
        model_name=MODEL_NAME,
        input_payload=input_json,
        max_steps=cfg_limits.max_steps,
        max_tokens=cfg_limits.max_tokens,
        timeout_seconds=cfg_limits.timeout_seconds,
        input_tokens=input_tokens,
        started_at=started_at,
    )
    db.add(run)
    db.flush()

    compiled = build_discovery_agent_graph()
    try:
        final_state = compiled.invoke(
            {
                "agent_input": agent_input,
                "limits": cfg_limits,
                "now": started_at,
                "tools_used": [],
                "steps_taken": 0,
                "trace": [],
            }
        )

        importance = final_state["importance"]
        trending = final_state["trending"]
        opportunity = final_state["opportunity"]
        breakdown = DiscoveryScoreBreakdown(
            importance=importance,
            trending=trending,
            content_opportunity=opportunity,
        )
        output = DiscoveryAgentOutput(
            primary_category=final_state["primary_category"],  # type: ignore[typeddict-item]
            categories=final_state["categories"],  # type: ignore[typeddict-item]
            entities=final_state["entities"],
            importance_score=importance.total,
            trending_score=trending.total,
            content_opportunity_score=opportunity.total,
            score_breakdown=breakdown,
        )

        output_json = output.model_dump(mode="json")
        output_tokens = _estimate_tokens(str(output_json))
        if input_tokens + output_tokens > cfg_limits.max_tokens:
            raise AgentExecutionLimitError(f"Agent exceeded max_tokens={cfg_limits.max_tokens}")

        elapsed_ms = max(1, int((time.perf_counter() - start_perf) * 1000))
        cost_usd = round(
            (input_tokens / 1000.0) * COST_PER_1K_INPUT_TOKENS_USD
            + (output_tokens / 1000.0) * COST_PER_1K_OUTPUT_TOKENS_USD,
            6,
        )

        event.primary_category = output.primary_category
        event.categories = list(output.categories)
        event.entities = list(output.entities)
        event.importance_score = output.importance_score
        event.trending_score = output.trending_score
        event.content_opportunity_score = output.content_opportunity_score
        event.score_breakdown = output.score_breakdown.model_dump(mode="json")
        event.classified_at = started_at
        db.add(event)

        _persist_normalized_entities_and_scores(db, event=event, output=output, now=started_at)

        run.status = "completed"
        run.output_payload = output_json
        run.tools_used = list(final_state.get("tools_used", []))
        run.steps_taken = int(final_state.get("steps_taken", 0))
        run.output_tokens = output_tokens
        run.duration_ms = elapsed_ms
        run.estimated_cost_usd = cost_usd
        run.completed_at = datetime.now(UTC)
        db.add(run)

        if record_history:
            db.add(
                DiscoveryEventHistory(
                    workspace_id=event.workspace_id,
                    discovery_event_id=event.id,
                    event_type="scored",
                    actor="discovery_agent_langgraph",
                    summary=(
                        f"Classified as {output.primary_category} "
                        f"(importance={output.importance_score:.2f}, "
                        f"trending={output.trending_score:.2f}, "
                        f"opportunity={output.content_opportunity_score:.2f})"
                    ),
                    metadata_json={
                        "agent_run_id": str(run.id),
                        "primary_category": output.primary_category,
                        "entities": output.entities,
                        "trace": final_state.get("trace", []),
                    },
                    occurred_at=started_at,
                )
            )

        db.commit()
        db.refresh(event)
        db.refresh(run)
        return output, run
    except Exception as exc:
        run.status = "failed"
        run.error_message = str(exc)[:1000]
        run.completed_at = datetime.now(UTC)
        run.duration_ms = max(1, int((time.perf_counter() - start_perf) * 1000))
        db.add(run)
        db.commit()
        raise
