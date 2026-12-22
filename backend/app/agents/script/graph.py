from __future__ import annotations

from collections.abc import Callable

from app.agents.script.nodes import (
    compose_scenes_node,
    extract_research_facts_node,
    finalize_script_node,
    plan_script_structure_node,
)
from app.agents.script.state import ScriptGraphState
from app.modules.research.models import ResearchReport

START = "__start__"
END = "__end__"

ScriptNodeFn = Callable[[ScriptGraphState], ScriptGraphState]


class ScriptStateGraph:
    """LangGraph-compatible state graph for the Script Agent pipeline."""

    def __init__(self) -> None:
        self._nodes: dict[str, ScriptNodeFn] = {}
        self._edges: dict[str, str] = {}
        self._entry_point: str | None = None

    def add_node(self, name: str, fn: ScriptNodeFn) -> None:
        self._nodes[name] = fn

    def add_edge(self, source: str, target: str) -> None:
        self._edges[source] = target

    def set_entry_point(self, name: str) -> None:
        self._entry_point = name

    def compile(self) -> CompiledScriptGraph:
        if self._entry_point is None or self._entry_point not in self._nodes:
            raise ValueError("ScriptStateGraph entry point is not set or missing")
        return CompiledScriptGraph(
            nodes=dict(self._nodes),
            edges=dict(self._edges),
            entry_point=self._entry_point,
        )


class CompiledScriptGraph:
    """Executable compiled state graph for script generation."""

    def __init__(
        self,
        *,
        nodes: dict[str, ScriptNodeFn],
        edges: dict[str, str],
        entry_point: str,
    ) -> None:
        self._nodes = nodes
        self._edges = edges
        self._entry_point = entry_point

    def invoke(self, initial_state: ScriptGraphState) -> ScriptGraphState:
        state: ScriptGraphState = dict(initial_state)  # type: ignore[assignment]
        current: str | None = self._entry_point
        visited = 0
        max_hops = len(self._nodes) + 2
        while current is not None and current != END:
            visited += 1
            if visited > max_hops:
                raise RuntimeError("Cycle detected in ScriptStateGraph")
            node_fn = self._nodes.get(current)
            if node_fn is None:
                raise ValueError(f"Unknown graph node: {current}")
            state = node_fn(state)
            current = self._edges.get(current, END)
        return state


def build_script_graph() -> CompiledScriptGraph:
    """Build and compile the 4-node Script Agent graph."""
    graph = ScriptStateGraph()
    graph.add_node("extract_research_facts", extract_research_facts_node)
    graph.add_node("plan_script_structure", plan_script_structure_node)
    graph.add_node("compose_scenes", compose_scenes_node)
    graph.add_node("finalize_script", finalize_script_node)

    graph.set_entry_point("extract_research_facts")
    graph.add_edge("extract_research_facts", "plan_script_structure")
    graph.add_edge("plan_script_structure", "compose_scenes")
    graph.add_edge("compose_scenes", "finalize_script")
    graph.add_edge("finalize_script", END)
    return graph.compile()


def run_script_graph(
    *,
    topic: str,
    audience: str,
    language: str,
    tone: str,
    video_format: str,
    duration_seconds: int,
    platform: str,
    content_category: str,
    report: ResearchReport | None = None,
    focus_instructions: str | None = None,
    model_name: str = "script-agent-v1",
) -> ScriptGraphState:
    """Execute the compiled Script Agent graph and return the final state."""
    compiled = build_script_graph()
    return compiled.invoke(
        {
            "topic": topic,
            "audience": audience,
            "language": language,
            "tone": tone,
            "video_format": video_format,
            "duration_seconds": duration_seconds,
            "platform": platform,
            "content_category": content_category,
            "report": report,
            "focus_instructions": focus_instructions,
            "model_name": model_name,
            "tools_used": [],
            "steps_taken": 0,
        }
    )
