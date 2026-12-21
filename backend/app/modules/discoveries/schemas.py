from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.sources.schemas import EventAttributionSummary

DISCOVERY_CATEGORIES: tuple[str, ...] = (
    "AI",
    "Machine Learning",
    "Generative AI",
    "Agentic AI",
    "LLMs",
    "Developer Tools",
    "Open Source",
    "Data Engineering",
    "Cloud",
    "Cybersecurity",
    "Research",
    "Technology Startups",
)

DiscoveryCategoryLiteral = Literal[
    "AI",
    "Machine Learning",
    "Generative AI",
    "Agentic AI",
    "LLMs",
    "Developer Tools",
    "Open Source",
    "Data Engineering",
    "Cloud",
    "Cybersecurity",
    "Research",
    "Technology Startups",
]


class ScoreComponentBreakdown(BaseModel):
    """Preserved breakdown of how an individual discovery score was computed."""

    factors: dict[str, float]
    total: float = Field(ge=0.0, le=1.0)
    explanation: str


class DiscoveryScoreBreakdown(BaseModel):
    """Preserved breakdowns for importance, trending, and content-opportunity scores."""

    importance: ScoreComponentBreakdown
    trending: ScoreComponentBreakdown
    content_opportunity: ScoreComponentBreakdown


class DiscoveryAgentLimits(BaseModel):
    """Execution limits enforced on every Discovery Agent run."""

    max_steps: int = Field(default=5, ge=1, le=20)
    max_tokens: int = Field(default=4096, ge=256, le=32768)
    timeout_seconds: int = Field(default=30, ge=1, le=300)


class DiscoveryAgentInput(BaseModel):
    """Typed input schema for the Discovery Agent."""

    event_id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    summary: str = ""
    source_count: int = Field(default=1, ge=0)
    article_count: int = Field(default=1, ge=0)
    official_sources_count: int = Field(default=0, ge=0)
    verified_sources_count: int = Field(default=0, ge=0)
    earliest_published_at: datetime | None = None
    latest_published_at: datetime | None = None
    existing_categories: list[str] = Field(default_factory=list)
    existing_entities: list[str] = Field(default_factory=list)


class DiscoveryAgentOutput(BaseModel):
    """Typed output schema produced by the Discovery Agent."""

    primary_category: DiscoveryCategoryLiteral
    categories: list[DiscoveryCategoryLiteral]
    entities: list[str]
    importance_score: float = Field(ge=0.0, le=1.0)
    trending_score: float = Field(ge=0.0, le=1.0)
    content_opportunity_score: float = Field(ge=0.0, le=1.0)
    score_breakdown: DiscoveryScoreBreakdown


class AgentRunSummary(BaseModel):
    """Serialized AgentRun metadata for auditing, limits, and cost tracking."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_name: str
    status: str
    model_name: str
    tools_used: list[str]
    max_steps: int
    steps_taken: int
    max_tokens: int
    input_tokens: int
    output_tokens: int
    timeout_seconds: int
    duration_ms: int
    estimated_cost_usd: float
    error_message: str | None = None
    started_at: datetime
    completed_at: datetime | None = None


class DiscoveryEventHistoryItem(BaseModel):
    """Serialized timeline entry for a discovery event."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_type: str
    actor: str
    summary: str
    metadata_json: dict[str, Any]
    occurred_at: datetime


class DiscoveryCardSummary(BaseModel):
    """Discovery feed card with primary attribution, categories, entities, and scores."""

    id: uuid.UUID
    title: str
    summary: str
    primary_category: str
    categories: list[str]
    entities: list[str]
    importance_score: float
    trending_score: float
    content_opportunity_score: float
    score_breakdown: dict[str, Any]
    classified_at: datetime | None = None
    earliest_published_at: datetime | None = None
    latest_published_at: datetime | None = None
    source_count: int
    article_count: int
    source_url: str | None = None
    publisher: str | None = None
    published_at: datetime | None = None
    source_identity: str | None = None
    verification_status: str | None = None
    attributions: list[EventAttributionSummary] = Field(default_factory=list)
    user_interaction: Literal["saved", "dismissed"] | None = None
    recommendation_score: float | None = None
    recommendation_reasons: list[str] = Field(default_factory=list)


class DiscoveryFeedResponse(BaseModel):
    """Cursor-paginated discovery feed response."""

    items: list[DiscoveryCardSummary]
    next_cursor: str | None = None
    has_more: bool = False
    total_count: int = 0


class DiscoveryDetailResponse(BaseModel):
    """Full discovery detail with source links, related announcements, and event history."""

    discovery: DiscoveryCardSummary
    related_announcements: list[DiscoveryCardSummary]
    event_history: list[DiscoveryEventHistoryItem]
    latest_agent_run: AgentRunSummary | None = None


class FollowTopicRequest(BaseModel):
    """Request payload to follow a discovery topic."""

    topic: str = Field(min_length=1, max_length=120)


class TopicFollowSummary(BaseModel):
    """Serialized followed topic record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    topic: str
    created_at: datetime


class DiscoveryInteractionResponse(BaseModel):
    """Serialized user save/dismiss interaction record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    discovery_event_id: uuid.UUID
    interaction_type: Literal["saved", "dismissed"]
    created_at: datetime
    updated_at: datetime


class SearchSuggestionItem(BaseModel):
    """Autocomplete suggestion returned for a partial discovery search query."""

    text: str
    kind: Literal["topic", "entity", "category", "discovery"]
    discovery_id: uuid.UUID | None = None


class SearchSuggestionsResponse(BaseModel):
    """Search suggestion list for a partial query."""

    query: str
    suggestions: list[SearchSuggestionItem]


class DiscoverySearchResponse(BaseModel):
    """Paginated search results across discovery events."""

    query: str
    items: list[DiscoveryCardSummary]
    next_cursor: str | None = None
    has_more: bool = False
    total_count: int = 0
