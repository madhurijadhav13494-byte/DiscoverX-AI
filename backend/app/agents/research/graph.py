from __future__ import annotations

import uuid
from collections.abc import Callable

from app.agents.provider import OpenRouterProvider
from app.agents.research.nodes import (
    collect_supporting_sources_node,
    compare_related_technologies_node,
    cross_check_facts_node,
    extract_key_claims_node,
    read_available_documentation_node,
    retrieve_original_announcement_node,
    synthesize_verified_report_node,
)
from app.agents.research.state import ResearchGraphState
from app.modules.sources.models import DiscoveryEvent, EventAttribution, NormalizedArticle

START = "__start__"
END = "__end__"

ResearchNodeFn = Callable[[ResearchGraphState], ResearchGraphState]


class ResearchStateGraph:
    """LangGraph-compatible state graph for the Research Agent pipeline."""

    def __init__(self) -> None:
        self._nodes: dict[str, ResearchNodeFn] = {}
        self._edges: dict[str, str] = {}
        self._entry_point: str | None = None

    def add_node(self, name: str, fn: ResearchNodeFn) -> None:
        self._nodes[name] = fn

    def add_edge(self, source: str, target: str) -> None:
        self._edges[source] = target

    def set_entry_point(self, name: str) -> None:
        self._entry_point = name

    def compile(self) -> CompiledResearchGraph:
        if self._entry_point is None or self._entry_point not in self._nodes:
            raise ValueError("ResearchStateGraph entry point is not set or missing")
        return CompiledResearchGraph(
            nodes=dict(self._nodes),
            edges=dict(self._edges),
            entry_point=self._entry_point,
        )


class CompiledResearchGraph:
    """Executable compiled state graph for research retrieval, verification, and synthesis."""

    def __init__(
        self,
        *,
        nodes: dict[str, ResearchNodeFn],
        edges: dict[str, str],
        entry_point: str,
    ) -> None:
        self._nodes = nodes
        self._edges = edges
        self._entry_point = entry_point

    def invoke(self, initial_state: ResearchGraphState) -> ResearchGraphState:
        state: ResearchGraphState = dict(initial_state)  # type: ignore[assignment]
        current: str | None = self._entry_point
        visited = 0
        max_hops = len(self._nodes) + 2
        while current is not None and current != END:
            visited += 1
            if visited > max_hops:
                raise RuntimeError("Cycle detected in ResearchStateGraph")
            node_fn = self._nodes.get(current)
            if node_fn is None:
                raise ValueError(f"Unknown graph node: {current}")
            state = node_fn(state)
            current = self._edges.get(current, END)
        return state


def build_research_graph() -> CompiledResearchGraph:
    """Construct and compile the Research Agent LangGraph workflow."""
    graph = ResearchStateGraph()
    graph.add_node("retrieve_original_announcement", retrieve_original_announcement_node)
    graph.add_node("collect_supporting_sources", collect_supporting_sources_node)
    graph.add_node("read_available_documentation", read_available_documentation_node)
    graph.add_node("extract_key_claims", extract_key_claims_node)
    graph.add_node("cross_check_facts", cross_check_facts_node)
    graph.add_node("compare_related_technologies", compare_related_technologies_node)
    graph.add_node("synthesize_verified_report", synthesize_verified_report_node)

    graph.set_entry_point("retrieve_original_announcement")
    graph.add_edge("retrieve_original_announcement", "collect_supporting_sources")
    graph.add_edge("collect_supporting_sources", "read_available_documentation")
    graph.add_edge("read_available_documentation", "extract_key_claims")
    graph.add_edge("extract_key_claims", "cross_check_facts")
    graph.add_edge("cross_check_facts", "compare_related_technologies")
    graph.add_edge("compare_related_technologies", "synthesize_verified_report")
    graph.add_edge("synthesize_verified_report", END)
    return graph.compile()


def run_research_graph(
    *,
    event: DiscoveryEvent,
    attributions: list[EventAttribution],
    articles_by_id: dict[uuid.UUID, NormalizedArticle],
    related_events: list[DiscoveryEvent],
    focus_prompt: str | None = None,
    model_name: str = "research-verifier-v1",
    provider_client: OpenRouterProvider | None = None,
) -> ResearchGraphState:
    """Execute the compiled Research Agent LangGraph for a discovery event."""
    compiled = build_research_graph()
    initial_state: ResearchGraphState = {
        "event": event,
        "attributions": attributions,
        "articles_by_id": articles_by_id,
        "related_events": related_events,
        "focus_prompt": focus_prompt,
        "model_name": model_name,
        "provider_client": provider_client or OpenRouterProvider(),
        "tools_used": [],
        "steps_taken": 0,
    }
    return compiled.invoke(initial_state)
