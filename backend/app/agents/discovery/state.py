from __future__ import annotations

from datetime import datetime
from typing import Any, TypedDict

from app.modules.discoveries.schemas import (
    DiscoveryAgentInput,
    DiscoveryAgentLimits,
    ScoreComponentBreakdown,
)


class DiscoveryGraphState(TypedDict, total=False):
    """Typed state passed across LangGraph nodes in the Discovery Agent pipeline."""

    agent_input: DiscoveryAgentInput
    limits: DiscoveryAgentLimits
    now: datetime
    primary_category: str
    categories: list[str]
    entities: list[str]
    importance: ScoreComponentBreakdown
    trending: ScoreComponentBreakdown
    opportunity: ScoreComponentBreakdown
    tools_used: list[str]
    steps_taken: int
    trace: list[dict[str, Any]]
