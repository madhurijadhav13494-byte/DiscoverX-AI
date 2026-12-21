from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.discoveries.models import AgentRun, DiscoveryEventHistory
from app.modules.discoveries.schemas import (
    DISCOVERY_CATEGORIES,
    DiscoveryAgentInput,
    DiscoveryAgentLimits,
    DiscoveryAgentOutput,
    DiscoveryScoreBreakdown,
    ScoreComponentBreakdown,
)
from app.modules.sources.models import DiscoveryEvent, EventAttribution
from app.modules.sources.normalization import classify_discovery, extract_entities

logger = logging.getLogger(__name__)

APPROVED_DISCOVERY_TOOLS: tuple[str, ...] = (
    "classify_category",
    "extract_tech_entities",
    "compute_importance_score",
    "compute_trending_score",
    "compute_opportunity_score",
)

MODEL_NAME = "deterministic-rule-v1"
COST_PER_1K_INPUT_TOKENS_USD = 0.0005
COST_PER_1K_OUTPUT_TOKENS_USD = 0.0015

_HIGH_IMPACT_KEYWORDS: tuple[str, ...] = (
    "release",
    "launch",
    "announced",
    "open source",
    "open-source",
    "benchmark",
    "breakthrough",
    "agentic",
    "model",
    "vulnerability",
    "cve",
    "sdk",
    "api",
)

_OPPORTUNITY_KEYWORDS: tuple[str, ...] = (
    "how to",
    "workflow",
    "tutorial",
    "guide",
    "agent",
    "developer",
    "benchmark",
    "comparison",
    "architecture",
    "open source",
    "demo",
)


class AgentExecutionLimitError(RuntimeError):
    """Raised when an agent run violates tool allowlist, step, token, or timeout limits."""


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _clamp01(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 4)


def _tool_classify_category(agent_input: DiscoveryAgentInput) -> tuple[str, list[str]]:
    raw_categories = classify_discovery(agent_input.title, agent_input.summary)
    valid_set = set(DISCOVERY_CATEGORIES)
    filtered = [c for c in raw_categories if c in valid_set]
    for existing in agent_input.existing_categories:
        if existing in valid_set and existing not in filtered:
            filtered.append(existing)
    if not filtered:
        filtered = ["AI"]
    # Pick the most specific category first (non-"AI" if available, otherwise "AI")
    primary = next((c for c in filtered if c != "AI"), filtered[0])
    return primary, filtered


def _tool_extract_tech_entities(agent_input: DiscoveryAgentInput) -> list[str]:
    extracted = extract_entities(agent_input.title, agent_input.summary)
    merged: list[str] = []
    for ent in [*extracted, *agent_input.existing_entities]:
        if ent and ent not in merged:
            merged.append(ent)
    return merged


def _tool_compute_importance_score(
    agent_input: DiscoveryAgentInput,
    entities: list[str],
    now: datetime,
) -> ScoreComponentBreakdown:
    authority = 0.25
    if agent_input.official_sources_count > 0:
        authority = 0.40
    elif agent_input.verified_sources_count > 0:
        authority = 0.32

    multi_source = min(0.25, max(0, agent_input.source_count - 1) * 0.12)
    entity_density = min(0.20, len(entities) * 0.05)

    pub_dt = _ensure_utc(agent_input.latest_published_at or agent_input.earliest_published_at)
    recency = 0.05
    if pub_dt is not None:
        age_hours = max(0.0, (now - pub_dt).total_seconds() / 3600.0)
        if age_hours <= 24:
            recency = 0.15
        elif age_hours <= 72:
            recency = 0.10

    total = _clamp01(authority + multi_source + entity_density + recency)
    return ScoreComponentBreakdown(
        factors={
            "authority_weight": round(authority, 4),
            "multi_source_boost": round(multi_source, 4),
            "entity_density": round(entity_density, 4),
            "recency_boost": round(recency, 4),
        },
        total=total,
        explanation=(
            f"Authority={authority:.2f}, multi_source={multi_source:.2f}, "
            f"entities={entity_density:.2f}, recency={recency:.2f}"
        ),
    )


def _tool_compute_trending_score(
    agent_input: DiscoveryAgentInput,
    now: datetime,
) -> ScoreComponentBreakdown:
    pub_dt = _ensure_utc(agent_input.latest_published_at or agent_input.earliest_published_at)
    recency_decay = 0.20
    if pub_dt is not None:
        age_hours = max(0.0, (now - pub_dt).total_seconds() / 3600.0)
        recency_decay = max(0.10, 0.50 * (0.5 ** (age_hours / 48.0)))

    velocity = min(0.30, agent_input.article_count * 0.12)
    source_diversity = min(0.20, agent_input.source_count * 0.10)

    total = _clamp01(recency_decay + velocity + source_diversity)
    return ScoreComponentBreakdown(
        factors={
            "recency_decay": round(recency_decay, 4),
            "article_velocity": round(velocity, 4),
            "source_diversity": round(source_diversity, 4),
        },
        total=total,
        explanation=(
            f"Recency_decay={recency_decay:.2f}, velocity={velocity:.2f}, "
            f"diversity={source_diversity:.2f}"
        ),
    )


def _tool_compute_opportunity_score(
    agent_input: DiscoveryAgentInput,
    entities: list[str],
) -> ScoreComponentBreakdown:
    haystack = f"{agent_input.title} {agent_input.summary}".lower()
    keyword_hits = sum(1 for kw in _OPPORTUNITY_KEYWORDS if kw in haystack)
    impact_hits = sum(1 for kw in _HIGH_IMPACT_KEYWORDS if kw in haystack)

    topic_relevance = min(0.45, 0.15 + keyword_hits * 0.08 + impact_hits * 0.05)
    verification_conf = (
        0.30
        if agent_input.official_sources_count > 0
        else 0.22 if agent_input.verified_sources_count > 0 else 0.12
    )
    entity_richness = min(0.25, len(entities) * 0.06)

    total = _clamp01(topic_relevance + verification_conf + entity_richness)
    return ScoreComponentBreakdown(
        factors={
            "topic_relevance": round(topic_relevance, 4),
            "verification_confidence": round(verification_conf, 4),
            "entity_richness": round(entity_richness, 4),
        },
        total=total,
        explanation=(
            f"Topic_relevance={topic_relevance:.2f}, verification={verification_conf:.2f}, "
            f"entity_richness={entity_richness:.2f}"
        ),
    )


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def run_discovery_agent_for_event(
    db: Session,
    *,
    event: DiscoveryEvent,
    limits: DiscoveryAgentLimits | None = None,
    record_history: bool = True,
) -> tuple[DiscoveryAgentOutput, AgentRun]:
    """Run the Discovery Agent on a DiscoveryEvent with typed I/O, limits, logging, and cost."""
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
        agent_name="discovery_agent",
        status="running",
        model_name=MODEL_NAME,
        input_payload=input_json,
        tools_used=[],
        max_steps=cfg_limits.max_steps,
        steps_taken=0,
        max_tokens=cfg_limits.max_tokens,
        input_tokens=input_tokens,
        output_tokens=0,
        timeout_seconds=cfg_limits.timeout_seconds,
        duration_ms=0,
        estimated_cost_usd=0.0,
        started_at=started_at,
    )
    db.add(run)
    db.flush()

    tools_used: list[str] = []

    def _invoke_tool(tool_name: str, fn: Callable[[], Any]) -> Any:
        if tool_name not in APPROVED_DISCOVERY_TOOLS:
            raise AgentExecutionLimitError(f"Unapproved tool requested: {tool_name}")
        if len(tools_used) >= cfg_limits.max_steps:
            raise AgentExecutionLimitError(f"Step limit exceeded ({cfg_limits.max_steps})")
        elapsed = time.perf_counter() - start_perf
        if elapsed > cfg_limits.timeout_seconds:
            raise AgentExecutionLimitError(f"Timeout exceeded ({cfg_limits.timeout_seconds}s)")
        tools_used.append(tool_name)
        return fn()

    try:
        primary_category, categories = _invoke_tool(
            "classify_category", lambda: _tool_classify_category(agent_input)
        )
        entities = _invoke_tool(
            "extract_tech_entities", lambda: _tool_extract_tech_entities(agent_input)
        )
        importance_bd = _invoke_tool(
            "compute_importance_score",
            lambda: _tool_compute_importance_score(agent_input, entities, started_at),
        )
        trending_bd = _invoke_tool(
            "compute_trending_score",
            lambda: _tool_compute_trending_score(agent_input, started_at),
        )
        opportunity_bd = _invoke_tool(
            "compute_opportunity_score",
            lambda: _tool_compute_opportunity_score(agent_input, entities),
        )

        breakdown = DiscoveryScoreBreakdown(
            importance=importance_bd,
            trending=trending_bd,
            content_opportunity=opportunity_bd,
        )
        output = DiscoveryAgentOutput(
            primary_category=primary_category,  # type: ignore[arg-type]
            categories=categories,  # type: ignore[arg-type]
            entities=entities,
            importance_score=importance_bd.total,
            trending_score=trending_bd.total,
            content_opportunity_score=opportunity_bd.total,
            score_breakdown=breakdown,
        )

        output_json = output.model_dump(mode="json")
        output_tokens = _estimate_tokens(str(output_json))
        if input_tokens + output_tokens > cfg_limits.max_tokens:
            raise AgentExecutionLimitError(
                f"Token limit exceeded ({input_tokens + output_tokens} > {cfg_limits.max_tokens})"
            )

        completed_at = datetime.now(UTC)
        duration_ms = max(1, int((time.perf_counter() - start_perf) * 1000))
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
        event.score_breakdown = output_json["score_breakdown"]
        event.classified_at = completed_at
        db.add(event)

        run.status = "completed"
        run.output_payload = output_json
        run.tools_used = tools_used
        run.steps_taken = len(tools_used)
        run.output_tokens = output_tokens
        run.duration_ms = duration_ms
        run.estimated_cost_usd = cost_usd
        run.completed_at = completed_at
        db.add(run)

        if record_history:
            db.add(
                DiscoveryEventHistory(
                    workspace_id=event.workspace_id,
                    discovery_event_id=event.id,
                    event_type="agent_classified_and_scored",
                    actor="discovery_agent",
                    summary=(
                        f"Classified as {output.primary_category}; "
                        f"importance={output.importance_score:.2f}, "
                        f"trending={output.trending_score:.2f}, "
                        f"opportunity={output.content_opportunity_score:.2f}"
                    ),
                    metadata_json={
                        "agent_run_id": str(run.id),
                        "primary_category": output.primary_category,
                        "entities": output.entities,
                        "estimated_cost_usd": cost_usd,
                    },
                    occurred_at=completed_at,
                )
            )

        db.flush()
        logger.info(
            "discovery_agent_completed",
            extra={
                "event_id": str(event.id),
                "workspace_id": str(event.workspace_id),
                "agent_run_id": str(run.id),
                "primary_category": output.primary_category,
                "importance_score": output.importance_score,
                "trending_score": output.trending_score,
                "content_opportunity_score": output.content_opportunity_score,
                "steps_taken": run.steps_taken,
                "estimated_cost_usd": cost_usd,
            },
        )
        return output, run
    except Exception as exc:
        run.status = "failed"
        run.tools_used = tools_used
        run.steps_taken = len(tools_used)
        run.duration_ms = max(1, int((time.perf_counter() - start_perf) * 1000))
        run.error_message = str(exc)
        run.completed_at = datetime.now(UTC)
        db.add(run)
        db.flush()
        logger.warning(
            "discovery_agent_failed",
            extra={
                "event_id": str(event.id),
                "agent_run_id": str(run.id),
                "error": str(exc),
            },
        )
        raise
