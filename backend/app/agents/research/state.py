from __future__ import annotations

import uuid
from typing import Any, TypedDict

from app.agents.provider import OpenRouterProvider
from app.modules.sources.models import DiscoveryEvent, EventAttribution, NormalizedArticle


class ResearchGraphState(TypedDict, total=False):
    """Typed state passed across Research Agent LangGraph nodes."""

    # Inputs
    event: DiscoveryEvent
    attributions: list[EventAttribution]
    articles_by_id: dict[uuid.UUID, NormalizedArticle]
    related_events: list[DiscoveryEvent]
    focus_prompt: str | None
    model_name: str
    provider_client: OpenRouterProvider

    # Intermediate artifacts
    primary_source: dict[str, Any] | None
    primary_citation: dict[str, Any] | None
    sources: list[dict[str, Any]]
    source_texts: list[str]
    documentation_notes: list[str]
    claims: list[dict[str, Any]]
    unverified_claims: list[dict[str, Any]]
    comparisons: list[dict[str, Any]]
    architecture: str | None

    # Output & observability
    report_payload: dict[str, Any]
    tools_used: list[str]
    steps_taken: int
    provider_name: str
    model_used: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    retries: int
    failures: int
    fallback_used: bool
    attempts: list[dict[str, Any]]
    error: str | None
