from __future__ import annotations

from typing import Any

from app.agents.video.state import VideoGraphState
from app.core.errors import AppError

TRANSITION_CYCLE = ["crossfade", "slide_left", "cut", "dissolve"]

LICENSED_STOCK_CATALOG: list[dict[str, Any]] = [
    {
        "external_asset_id": "pexels-tech-001",
        "asset_type": "licensed_stock_video",
        "source_provider": "pexels_cc0",
        "title": "Developer workstation and neural network visualization",
        "media_url": "https://assets.discoverx.ai/licensed/pexels-tech-001.mp4",
        "license_type": "Pexels-Free-License",
        "license_url": "https://www.pexels.com/license/",
        "attribution": "Pexels Creator Studio (Licensed)",
        "keywords": ("code", "developer", "runtime", "api", "terminal", "hook", "intro"),
    },
    {
        "external_asset_id": "unsplash-arch-002",
        "asset_type": "licensed_stock_image",
        "source_provider": "unsplash_license",
        "title": "Cloud architecture diagram and server rack",
        "media_url": "https://assets.discoverx.ai/licensed/unsplash-arch-002.jpg",
        "license_type": "Unsplash-License",
        "license_url": "https://unsplash.com/license",
        "attribution": "Unsplash Contributor (Licensed)",
        "keywords": ("architecture", "cloud", "pipeline", "system", "scale", "model"),
    },
    {
        "external_asset_id": "gen-img-003",
        "asset_type": "approved_generated_image",
        "source_provider": "discoverx_approved_gen",
        "title": "Approved AI-generated editorial studio backdrop",
        "media_url": "https://assets.discoverx.ai/approved-gen/gen-img-003.png",
        "license_type": "DiscoverX-Approved-Gen-Commercial",
        "license_url": "https://discoverx.ai/licenses/generated-assets",
        "attribution": "DiscoverX Approved Image Generator",
        "keywords": ("ai", "agent", "benchmark", "comparison", "future", "conclusion"),
    },
    {
        "external_asset_id": "pexels-cta-004",
        "asset_type": "licensed_stock_video",
        "source_provider": "pexels_cc0",
        "title": "Minimalist studio workspace call-to-action motion",
        "media_url": "https://assets.discoverx.ai/licensed/pexels-cta-004.mp4",
        "license_type": "Pexels-Free-License",
        "license_url": "https://www.pexels.com/license/",
        "attribution": "Pexels Creator Studio (Licensed)",
        "keywords": ("subscribe", "cta", "action", "summary", "takeaway"),
    },
]


def _format_srt_ts(seconds: int) -> str:
    hrs = seconds // 3600
    mins = (seconds % 3600) // 60
    secs = seconds % 60
    return f"{hrs:02d}:{mins:02d}:{secs:02d},000"


def _format_vtt_ts(seconds: int) -> str:
    hrs = seconds // 3600
    mins = (seconds % 3600) // 60
    secs = seconds % 60
    return f"{hrs:02d}:{mins:02d}:{secs:02d}.000"


def select_licensed_asset(
    scene_number: int,
    visual_instructions: str,
    title: str,
    overrides_by_scene: dict[int, dict[str, Any]],
) -> dict[str, Any]:
    """Select a licensed stock media or approved generated image asset for a scene."""
    if scene_number in overrides_by_scene:
        override = overrides_by_scene[scene_number]
        if (
            not override.get("is_licensed", False)
            or not override.get("copyright_cleared", False)
            or not override.get("approved_for_use", False)
        ):
            raise AppError(
                f"Scene {scene_number} asset '{override.get('title')}' "
                "is not licensed or copyright-cleared",
                status_code=422,
                code="UNLICENSED_MEDIA_REJECTED",
            )
        return {
            "scene_number": scene_number,
            "asset_type": override["asset_type"],
            "source_provider": override["source_provider"],
            "external_asset_id": f"override-{scene_number}",
            "title": override["title"],
            "media_url": override["media_url"],
            "license_type": override["license_type"],
            "license_url": None,
            "attribution": "Workspace Licensed Override",
            "is_licensed": True,
            "copyright_cleared": True,
            "approved_for_use": True,
        }

    haystack = f"{title} {visual_instructions}".lower()
    best_match = LICENSED_STOCK_CATALOG[(scene_number - 1) % len(LICENSED_STOCK_CATALOG)]
    for candidate in LICENSED_STOCK_CATALOG:
        if any(kw in haystack for kw in candidate["keywords"]):
            best_match = candidate
            break

    return {
        "scene_number": scene_number,
        "asset_type": best_match["asset_type"],
        "source_provider": best_match["source_provider"],
        "external_asset_id": best_match["external_asset_id"],
        "title": best_match["title"],
        "media_url": best_match["media_url"],
        "license_type": best_match["license_type"],
        "license_url": best_match["license_url"],
        "attribution": best_match["attribution"],
        "is_licensed": True,
        "copyright_cleared": True,
        "approved_for_use": True,
    }


def plan_scenes_node(state: VideoGraphState) -> VideoGraphState:
    """Node 1: Plan timed scenes and transitions from the approved script."""
    raw_scenes = list(state.get("raw_scenes") or [])
    if not raw_scenes:
        duration_default = max(15, int(state.get("script_duration_seconds") or 30) // 2)
        hook = str(state.get("script_hook") or "").strip()
        intro = str(state.get("script_introduction") or "").strip()
        conclusion = str(state.get("script_conclusion") or "").strip()
        cta = str(state.get("script_call_to_action") or "").strip()
        raw_scenes = [
            {
                "scene_number": 1,
                "title": "Hook & Introduction",
                "narration": f"{hook} {intro}".strip(),
                "visual_instructions": (
                    state.get("script_visual_instructions") or "Clean title card"
                ),
                "duration_seconds": duration_default,
            },
            {
                "scene_number": 2,
                "title": "Conclusion & Call to Action",
                "narration": f"{conclusion} {cta}".strip(),
                "visual_instructions": "Summary and call to action overlay",
                "duration_seconds": duration_default,
            },
        ]

    branding = dict(state.get("branding_config") or {})
    preferred_transition = branding.get("transition_style")

    scene_plan: list[dict[str, Any]] = []
    cursor = 0
    for idx, raw in enumerate(raw_scenes, start=1):
        scene_num = int(raw.get("scene_number") or idx)
        duration = max(5, int(raw.get("duration_seconds") or 15))
        title = str(raw.get("title") or f"Scene {scene_num}")
        narration = str(raw.get("narration") or "")
        visual = str(raw.get("visual_instructions") or "Studio B-roll")
        transition = (
            str(preferred_transition)
            if preferred_transition
            else TRANSITION_CYCLE[(idx - 1) % len(TRANSITION_CYCLE)]
        )
        scene_plan.append(
            {
                "scene_number": scene_num,
                "title": title,
                "narration": narration,
                "visual_instructions": visual,
                "duration_seconds": duration,
                "start_time_seconds": cursor,
                "end_time_seconds": cursor + duration,
                "transition": transition,
            }
        )
        cursor += duration

    return {
        **state,
        "scene_plan": scene_plan,
        "total_duration_seconds": cursor,
    }


def select_media_assets_node(state: VideoGraphState) -> VideoGraphState:
    """Node 2: Select licensed stock media or approved generated images for each scene."""
    overrides_by_scene = {
        int(item["scene_number"]): item for item in (state.get("asset_overrides") or [])
    }
    scene_plan = list(state.get("scene_plan") or [])
    enriched_plan: list[dict[str, Any]] = []
    selected_assets: list[dict[str, Any]] = []

    for scene in scene_plan:
        asset = select_licensed_asset(
            int(scene["scene_number"]),
            str(scene.get("visual_instructions") or ""),
            str(scene.get("title") or ""),
            overrides_by_scene,
        )
        selected_assets.append(asset)
        enriched_plan.append(
            {
                **scene,
                "asset_type": asset["asset_type"],
                "asset_title": asset["title"],
                "asset_source_provider": asset["source_provider"],
                "asset_license_type": asset["license_type"],
                "asset_media_url": asset["media_url"],
                "copyright_cleared": True,
            }
        )

    return {
        **state,
        "scene_plan": enriched_plan,
        "selected_assets": selected_assets,
    }


def synthesize_audio_subtitles_node(state: VideoGraphState) -> VideoGraphState:
    """Node 3: Synthesize TTS voiceover metadata, background audio config, and SRT/VTT subtitles."""
    scene_plan = list(state.get("scene_plan") or [])
    branding = dict(state.get("branding_config") or {})
    language = str(state.get("script_language") or "en")

    segments: list[dict[str, Any]] = []
    srt_lines: list[str] = []
    vtt_lines: list[str] = ["WEBVTT", ""]
    total_words = 0

    for idx, scene in enumerate(scene_plan, start=1):
        text = str(scene.get("narration") or scene.get("title") or "").strip()
        words = len(text.split())
        total_words += words
        start_s = int(scene["start_time_seconds"])
        end_s = int(scene["end_time_seconds"])

        segments.append(
            {
                "scene_number": scene["scene_number"],
                "start_time_seconds": start_s,
                "end_time_seconds": end_s,
                "word_count": words,
                "text": text,
            }
        )
        srt_lines.extend(
            [
                str(idx),
                f"{_format_srt_ts(start_s)} --> {_format_srt_ts(end_s)}",
                text,
                "",
            ]
        )
        vtt_lines.extend(
            [
                f"{_format_vtt_ts(start_s)} --> {_format_vtt_ts(end_s)}",
                text,
                "",
            ]
        )

    total_duration = scene_plan[-1]["end_time_seconds"] if scene_plan else 0
    voiceover_metadata = {
        "voice_profile": branding.get("voice_profile", "neural-en-studio"),
        "voiceover_volume": int(branding.get("voiceover_volume", 100)),
        "voiceover_speed": float(branding.get("voiceover_speed", 1.0)),
        "language": language,
        "duration_seconds": total_duration,
        "word_count": total_words,
        "audio_codec": "aac",
        "sample_rate_hz": 44100,
        "background_audio_enabled": bool(branding.get("include_background_audio", True)),
        "background_audio_track": branding.get("background_audio_track", "ambient-tech-pulse-cc0"),
        "background_audio_volume": int(branding.get("background_audio_volume", 35)),
        "segments": segments,
    }

    return {
        **state,
        "voiceover_metadata": voiceover_metadata,
        "subtitles_srt": "\n".join(srt_lines).strip() + "\n",
        "subtitles_vtt": "\n".join(vtt_lines).strip() + "\n",
    }


def apply_branding_and_finalize_node(state: VideoGraphState) -> VideoGraphState:
    """Node 4: Apply workspace branding, subtitle preferences, and finalize Video Agent output."""
    branding = dict(state.get("branding_config") or {})
    include_subtitles = bool(branding.get("include_subtitles", True))
    branding_summary = {
        "brand_name": branding.get("brand_name", "DiscoverX Studio"),
        "primary_color": branding.get("primary_color", "#2563eb"),
        "font_family": branding.get("font_family", "Inter"),
        "logo_url": branding.get("logo_url"),
        "include_subtitles": include_subtitles,
        "include_background_audio": bool(branding.get("include_background_audio", True)),
        "transitions_applied": [
            s.get("transition") for s in (state.get("scene_plan") or []) if s.get("transition")
        ],
    }

    return {
        **state,
        "subtitles_srt": state.get("subtitles_srt", "") if include_subtitles else "",
        "subtitles_vtt": state.get("subtitles_vtt", "") if include_subtitles else "",
        "branding_summary": branding_summary,
        "model_name": "video-agent-v1",
    }
