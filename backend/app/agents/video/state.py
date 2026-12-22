from __future__ import annotations

from typing import Any, TypedDict


class VideoGraphState(TypedDict, total=False):
    """State passed through the Video Agent pipeline."""

    script_title: str
    script_language: str
    script_hook: str
    script_introduction: str
    script_conclusion: str
    script_call_to_action: str
    script_visual_instructions: str | None
    script_duration_seconds: int
    raw_scenes: list[dict[str, Any]]
    asset_overrides: list[dict[str, Any]]
    branding_config: dict[str, Any]
    render_provider: str

    scene_plan: list[dict[str, Any]]
    selected_assets: list[dict[str, Any]]
    total_duration_seconds: int
    voiceover_metadata: dict[str, Any]
    subtitles_srt: str
    subtitles_vtt: str
    branding_summary: dict[str, Any]
    model_name: str
