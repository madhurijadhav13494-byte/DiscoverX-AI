from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from app.agents.publishing.nodes import (
    enforce_approval_gate_node,
    prepare_metadata_node,
    validate_compatibility_node,
)
from app.agents.publishing.state import PublishingGraphState
from app.modules.social.models import SocialAccount
from app.modules.videos.models import VideoJob

START = "__start__"
END = "__end__"

PublishingNodeFn = Callable[[PublishingGraphState], PublishingGraphState]


class PublishingStateGraph:
    """LangGraph-compatible state graph for the Publishing Agent pipeline."""

    def __init__(self) -> None:
        self._nodes: dict[str, PublishingNodeFn] = {}
        self._edges: dict[str, str] = {}
        self._entry_point: str | None = None

    def add_node(self, name: str, fn: PublishingNodeFn) -> None:
        self._nodes[name] = fn

    def add_edge(self, source: str, target: str) -> None:
        self._edges[source] = target

    def set_entry_point(self, name: str) -> None:
        self._entry_point = name

    def compile(self) -> CompiledPublishingGraph:
        if self._entry_point is None or self._entry_point not in self._nodes:
            raise ValueError("PublishingStateGraph entry point is not set or missing")
        return CompiledPublishingGraph(
            nodes=dict(self._nodes),
            edges=dict(self._edges),
            entry_point=self._entry_point,
        )


class CompiledPublishingGraph:
    """Executable compiled state graph for publishing validation and preparation."""

    def __init__(
        self,
        *,
        nodes: dict[str, PublishingNodeFn],
        edges: dict[str, str],
        entry_point: str,
    ) -> None:
        self._nodes = nodes
        self._edges = edges
        self._entry_point = entry_point

    def invoke(self, initial_state: PublishingGraphState) -> PublishingGraphState:
        state: PublishingGraphState = dict(initial_state)  # type: ignore[assignment]
        current: str | None = self._entry_point
        visited = 0
        max_hops = len(self._nodes) + 2
        while current is not None and current != END:
            visited += 1
            if visited > max_hops:
                raise RuntimeError("Cycle detected in PublishingStateGraph")
            node_fn = self._nodes.get(current)
            if node_fn is None:
                raise ValueError(f"Unknown graph node: {current}")
            state = node_fn(state)
            current = self._edges.get(current, END)
        return state


def build_publishing_graph() -> CompiledPublishingGraph:
    """Build and compile the 3-node Publishing Agent graph."""
    graph = PublishingStateGraph()
    graph.add_node("validate_compatibility", validate_compatibility_node)
    graph.add_node("prepare_metadata", prepare_metadata_node)
    graph.add_node("enforce_approval_gate", enforce_approval_gate_node)

    graph.set_entry_point("validate_compatibility")
    graph.add_edge("validate_compatibility", "prepare_metadata")
    graph.add_edge("prepare_metadata", "enforce_approval_gate")
    graph.add_edge("enforce_approval_gate", END)
    return graph.compile()


def run_publishing_graph(
    *,
    video_job: VideoJob,
    account: SocialAccount,
    scheduled_for: datetime | None = None,
    caption_override: str | None = None,
    hashtags_override: list[str] | None = None,
    thumbnail_title: str | None = None,
) -> PublishingGraphState:
    """Execute the compiled Publishing Agent graph for a video and target social account."""
    compiled = build_publishing_graph()
    return compiled.invoke(
        {
            "video_job": video_job,
            "account": account,
            "scheduled_for": scheduled_for,
            "caption_override": caption_override,
            "hashtags_override": hashtags_override,
            "thumbnail_title": thumbnail_title,
        }
    )
