from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.agents.video.nodes import (
    apply_branding_and_finalize_node,
    plan_scenes_node,
    select_media_assets_node,
    synthesize_audio_subtitles_node,
)
from app.agents.video.state import VideoGraphState
from app.modules.content.models import Script

START = "__start__"
END = "__end__"

VideoNodeFn = Callable[[VideoGraphState], VideoGraphState]


class VideoStateGraph:
    """LangGraph-compatible state graph for the Video Agent pipeline."""

    def __init__(self) -> None:
        self._nodes: dict[str, VideoNodeFn] = {}
        self._edges: dict[str, str] = {}
        self._entry_point: str | None = None

    def add_node(self, name: str, fn: VideoNodeFn) -> None:
        self._nodes[name] = fn

    def add_edge(self, source: str, target: str) -> None:
        self._edges[source] = target

    def set_entry_point(self, name: str) -> None:
        self._entry_point = name

    def compile(self) -> CompiledVideoGraph:
        if self._entry_point is None or self._entry_point not in self._nodes:
            raise ValueError("VideoStateGraph entry point is not set or missing")
        return CompiledVideoGraph(
            nodes=dict(self._nodes),
            edges=dict(self._edges),
            entry_point=self._entry_point,
        )


class CompiledVideoGraph:
    """Executable compiled state graph for video planning and synthesis."""

    def __init__(
        self,
        *,
        nodes: dict[str, VideoNodeFn],
        edges: dict[str, str],
        entry_point: str,
    ) -> None:
        self._nodes = nodes
        self._edges = edges
        self._entry_point = entry_point

    def invoke(self, initial_state: VideoGraphState) -> VideoGraphState:
        state: VideoGraphState = dict(initial_state)  # type: ignore[assignment]
        current: str | None = self._entry_point
        visited = 0
        max_hops = len(self._nodes) + 2
        while current is not None and current != END:
            visited += 1
            if visited > max_hops:
                raise RuntimeError("Cycle detected in VideoStateGraph")
            node_fn = self._nodes.get(current)
            if node_fn is None:
                raise ValueError(f"Unknown graph node: {current}")
            state = node_fn(state)
            current = self._edges.get(current, END)
        return state


def build_video_graph() -> CompiledVideoGraph:
    """Build and compile the 4-node Video Agent graph."""
    graph = VideoStateGraph()
    graph.add_node("plan_scenes", plan_scenes_node)
    graph.add_node("select_media_assets", select_media_assets_node)
    graph.add_node("synthesize_audio_subtitles", synthesize_audio_subtitles_node)
    graph.add_node("apply_branding_and_finalize", apply_branding_and_finalize_node)

    graph.set_entry_point("plan_scenes")
    graph.add_edge("plan_scenes", "select_media_assets")
    graph.add_edge("select_media_assets", "synthesize_audio_subtitles")
    graph.add_edge("synthesize_audio_subtitles", "apply_branding_and_finalize")
    graph.add_edge("apply_branding_and_finalize", END)
    return graph.compile()


def run_video_graph(
    *,
    script: Script,
    branding_config: dict[str, Any] | None = None,
    asset_overrides: list[dict[str, Any]] | None = None,
    render_provider: str = "template",
) -> VideoGraphState:
    """Execute the compiled Video Agent graph for an approved script."""
    compiled = build_video_graph()
    return compiled.invoke(
        {
            "script_title": script.title,
            "script_language": script.language,
            "script_hook": script.hook,
            "script_introduction": script.introduction,
            "script_conclusion": script.conclusion,
            "script_call_to_action": script.call_to_action,
            "script_visual_instructions": script.visual_instructions,
            "script_duration_seconds": script.duration_seconds,
            "raw_scenes": list(script.scenes or []),
            "asset_overrides": list(asset_overrides or []),
            "branding_config": dict(branding_config or {}),
            "render_provider": render_provider,
        }
    )
