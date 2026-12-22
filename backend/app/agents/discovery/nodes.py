from __future__ import annotations

from datetime import UTC, datetime

from app.agents.discovery.state import DiscoveryGraphState
from app.modules.discoveries.agent import (
    APPROVED_DISCOVERY_TOOLS,
    AgentExecutionLimitError,
    _tool_classify_category,
    _tool_compute_importance_score,
    _tool_compute_opportunity_score,
    _tool_compute_trending_score,
    _tool_extract_tech_entities,
)


def _record_step(state: DiscoveryGraphState, *, node: str, tool: str) -> None:
    limits = state["limits"]
    if tool not in APPROVED_DISCOVERY_TOOLS:
        raise AgentExecutionLimitError(f"Tool '{tool}' is not in discovery allowlist")
    steps = int(state.get("steps_taken", 0)) + 1
    if steps > limits.max_steps:
        raise AgentExecutionLimitError(f"Agent exceeded max_steps={limits.max_steps}")
    state["steps_taken"] = steps
    tools_used = list(state.get("tools_used", []))
    tools_used.append(tool)
    state["tools_used"] = tools_used
    trace = list(state.get("trace", []))
    trace.append({"node": node, "tool": tool, "step": steps})
    state["trace"] = trace


def classify_categories_node(state: DiscoveryGraphState) -> DiscoveryGraphState:
    """LangGraph node: classify primary and secondary discovery categories."""
    _record_step(state, node="classify_categories", tool="classify_category")
    primary, categories = _tool_classify_category(state["agent_input"])
    state["primary_category"] = primary
    state["categories"] = categories
    return state


def extract_entities_node(state: DiscoveryGraphState) -> DiscoveryGraphState:
    """LangGraph node: extract normalized technology entities."""
    _record_step(state, node="extract_entities", tool="extract_tech_entities")
    state["entities"] = _tool_extract_tech_entities(state["agent_input"])
    return state


def score_importance_node(state: DiscoveryGraphState) -> DiscoveryGraphState:
    """LangGraph node: compute importance score with preserved breakdown."""
    _record_step(state, node="score_importance", tool="compute_importance_score")
    now = state.get("now") or datetime.now(UTC)
    state["importance"] = _tool_compute_importance_score(
        state["agent_input"], state.get("entities", []), now
    )
    return state


def score_trending_node(state: DiscoveryGraphState) -> DiscoveryGraphState:
    """LangGraph node: compute trending score with preserved breakdown."""
    _record_step(state, node="score_trending", tool="compute_trending_score")
    now = state.get("now") or datetime.now(UTC)
    state["trending"] = _tool_compute_trending_score(state["agent_input"], now)
    return state


def score_opportunity_node(state: DiscoveryGraphState) -> DiscoveryGraphState:
    """LangGraph node: compute content opportunity score with preserved breakdown."""
    _record_step(state, node="score_opportunity", tool="compute_opportunity_score")
    state["opportunity"] = _tool_compute_opportunity_score(
        state["agent_input"], state.get("entities", [])
    )
    return state
