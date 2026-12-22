from __future__ import annotations

from typing import Any, TypedDict

from app.agents.provider import OpenRouterProvider
from app.modules.research.models import ResearchReport


class ScriptGraphState(TypedDict, total=False):
    """Typed state passed across Script Agent LangGraph nodes."""

    # Inputs
    topic: str
    audience: str
    language: str
    tone: str
    video_format: str
    duration_seconds: int
    platform: str
    content_category: str
    report: ResearchReport | None
    focus_instructions: str | None
    model_name: str
    provider_client: OpenRouterProvider | None

    # Intermediate artifacts
    lang_label: str
    language_pack: dict[str, str]
    verified_facts: dict[str, Any]
    title: str
    hook: str
    introduction: str
    scenes: list[dict[str, Any]]
    visual_instructions: str
    subtitle_text: str
    conclusion: str
    call_to_action: str

    # Output & observability
    script_payload: dict[str, Any]
    tools_used: list[str]
    steps_taken: int
    provider_name: str
    model_used: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    fallback_used: bool
