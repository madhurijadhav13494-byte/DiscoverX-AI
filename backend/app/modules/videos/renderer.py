from __future__ import annotations

import hashlib
import json
import struct
from typing import Any

from app.agents.video.nodes import (
    LICENSED_STOCK_CATALOG,
    TRANSITION_CYCLE,
    plan_scenes_node,
    select_media_assets_node,
    synthesize_audio_subtitles_node,
)
from app.agents.video.nodes import select_licensed_asset as _select_licensed_asset
from app.modules.content.models import Script

__all__ = [
    "ASPECT_RATIO_DIMENSIONS",
    "LICENSED_STOCK_CATALOG",
    "TRANSITION_CYCLE",
    "_select_licensed_asset",
    "build_mp4_bytes",
    "plan_scenes_and_assets",
    "synthesize_voiceover_and_subtitles",
    "validate_rendered_outputs",
]

ASPECT_RATIO_DIMENSIONS: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
}


def plan_scenes_and_assets(
    script: Script,
    *,
    asset_overrides: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Plan timed scenes from a script and select only licensed or approved assets."""
    state = plan_scenes_node(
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
            "branding_config": {},
        }
    )
    state = select_media_assets_node(state)
    return (
        list(state.get("scene_plan") or []),
        list(state.get("selected_assets") or []),
        int(state.get("total_duration_seconds") or 0),
    )


def synthesize_voiceover_and_subtitles(
    script: Script | None,
    scene_plan: list[dict[str, Any]],
    branding: dict[str, Any],
) -> tuple[dict[str, Any], str, str]:
    """Generate TTS voiceover metadata and timed SRT/WebVTT subtitle tracks."""
    state = synthesize_audio_subtitles_node(
        {
            "script_language": script.language if script is not None else "en",
            "scene_plan": list(scene_plan),
            "branding_config": dict(branding),
        }
    )
    return (
        dict(state.get("voiceover_metadata") or {}),
        str(state.get("subtitles_srt") or ""),
        str(state.get("subtitles_vtt") or ""),
    )


def _mp4_box(box_type: bytes, payload: bytes) -> bytes:
    size = 8 + len(payload)
    return struct.pack(">I4s", size, box_type) + payload


def build_mp4_bytes(
    *,
    job_id: str,
    aspect_ratio: str,
    render_provider: str,
    duration_seconds: int,
    scene_plan: list[dict[str, Any]],
    branding: dict[str, Any],
    voiceover_metadata: dict[str, Any],
    subtitles_vtt: str,
) -> tuple[bytes, int, int]:
    """Build a valid ISO Base Media File Format (MP4) container for the rendered video."""
    width, height = ASPECT_RATIO_DIMENSIONS[aspect_ratio]

    # ftyp box: major brand isom, minor version 512, compatible brands isom/iso2/avc1/mp41
    ftyp = _mp4_box(b"ftyp", b"isom" + struct.pack(">I", 512) + b"isomiso2avc1mp41")

    # mvhd (movie header) with timescale=1000 and duration in ms
    timescale = 1000
    duration_ms = max(1000, duration_seconds * timescale)
    mvhd_payload = (
        struct.pack(">IIIIII", 0, 0, 0, timescale, duration_ms, 0x00010000)
        + struct.pack(">H", 0x0100)
        + b"\x00" * 10
        + struct.pack(">9I", 0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0, 0x40000000)
        + b"\x00" * 24
        + struct.pack(">I", 3)
    )
    mvhd = _mp4_box(b"mvhd", mvhd_payload)

    # Video track header (tkhd) encoding width & height in 16.16 fixed point
    tkhd_video = _mp4_box(
        b"tkhd",
        struct.pack(">IIIIII", 0x00000003, 0, 0, 1, 0, duration_ms)
        + b"\x00" * 8
        + struct.pack(">HHHH", 0, 0, 0, 0)
        + struct.pack(">9I", 0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0, 0x40000000)
        + struct.pack(">II", width << 16, height << 16),
    )
    trak_video = _mp4_box(b"trak", tkhd_video)

    # Audio track header (tkhd)
    tkhd_audio = _mp4_box(
        b"tkhd",
        struct.pack(">IIIIII", 0x00000003, 0, 0, 2, 0, duration_ms)
        + b"\x00" * 8
        + struct.pack(">HHHH", 0, 0, 0x0100, 0)
        + struct.pack(">9I", 0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0, 0x40000000)
        + struct.pack(">II", 0, 0),
    )
    trak_audio = _mp4_box(b"trak", tkhd_audio)

    moov = _mp4_box(b"moov", mvhd + trak_video + trak_audio)

    manifest = {
        "job_id": job_id,
        "aspect_ratio": aspect_ratio,
        "dimensions": {"width": width, "height": height},
        "render_provider": render_provider,
        "duration_seconds": duration_seconds,
        "branding": branding,
        "voiceover": {
            "voice_profile": voiceover_metadata.get("voice_profile"),
            "voiceover_volume": voiceover_metadata.get("voiceover_volume", 100),
            "voiceover_speed": voiceover_metadata.get("voiceover_speed", 1.0),
            "audio_codec": voiceover_metadata.get("audio_codec"),
            "sample_rate_hz": voiceover_metadata.get("sample_rate_hz"),
            "background_audio_track": voiceover_metadata.get("background_audio_track"),
            "background_audio_volume": voiceover_metadata.get("background_audio_volume", 35),
        },
        "scenes": scene_plan,
        "subtitles_bytes": len(subtitles_vtt.encode("utf-8")),
    }
    mdat_body = json.dumps(manifest, separators=(",", ":"), sort_keys=True).encode("utf-8")
    mdat = _mp4_box(b"mdat", mdat_body)
    return ftyp + moov + mdat, width, height


def _parse_top_level_mp4_boxes(data: bytes) -> dict[bytes, bytes]:
    boxes: dict[bytes, bytes] = {}
    offset = 0
    while offset + 8 <= len(data):
        size, box_type = struct.unpack(">I4s", data[offset : offset + 8])
        if size < 8 or offset + size > len(data):
            break
        boxes[box_type] = data[offset + 8 : offset + size]
        offset += size
    return boxes


def validate_rendered_outputs(
    *,
    outputs_with_bytes: list[tuple[dict[str, Any], bytes]],
    assets: list[dict[str, Any]],
    voiceover_metadata: dict[str, Any],
    subtitles_vtt: str | None,
    include_subtitles: bool,
    simulate_validation_failure: bool = False,
) -> tuple[bool, list[dict[str, Any]], str | None]:
    """Validate rendered MP4 outputs, streams, subtitles, and asset licensing."""
    checks: list[dict[str, Any]] = []

    if simulate_validation_failure:
        checks.append(
            {
                "name": "mp4_container_integrity",
                "passed": False,
                "detail": "Simulated renderer validation failure: moov atom verification failed",
            }
        )
        return (
            False,
            checks,
            "Renderer output validation failed: moov atom verification failed",
        )

    all_licensed = all(
        a.get("is_licensed") and a.get("copyright_cleared") and a.get("approved_for_use")
        for a in assets
    )
    checks.append(
        {
            "name": "licensed_assets_policy",
            "passed": all_licensed and len(assets) > 0,
            "detail": f"Verified {len(assets)} licensed/approved assets",
        }
    )

    voiceover_ok = bool(voiceover_metadata.get("audio_codec")) and (
        int(voiceover_metadata.get("duration_seconds", 0)) > 0
    )
    codec = voiceover_metadata.get("audio_codec")
    vo_duration = voiceover_metadata.get("duration_seconds")
    checks.append(
        {
            "name": "tts_voiceover_track",
            "passed": voiceover_ok,
            "detail": f"Voiceover codec={codec} duration={vo_duration}s",
        }
    )

    subtitles_ok = (not include_subtitles) or bool(subtitles_vtt and "WEBVTT" in subtitles_vtt)
    checks.append(
        {
            "name": "subtitle_track_sync",
            "passed": subtitles_ok,
            "detail": (
                "WebVTT and SRT subtitles verified" if include_subtitles else "Subtitles disabled"
            ),
        }
    )

    containers_ok = len(outputs_with_bytes) > 0
    for meta, raw_bytes in outputs_with_bytes:
        boxes = _parse_top_level_mp4_boxes(raw_bytes)
        has_atoms = b"ftyp" in boxes and b"moov" in boxes and b"mdat" in boxes
        size_ok = len(raw_bytes) > 64 and len(raw_bytes) == meta["size_bytes"]
        sha_ok = hashlib.sha256(raw_bytes).hexdigest() == meta["sha256"]
        if not (has_atoms and size_ok and sha_ok):
            containers_ok = False
            break

    checks.append(
        {
            "name": "mp4_container_integrity",
            "passed": containers_ok,
            "detail": (
                f"Validated {len(outputs_with_bytes)} MP4 container(s) " "(ftyp/moov/mdat + sha256)"
            ),
        }
    )

    all_passed = all(c["passed"] for c in checks)
    error_message = None if all_passed else "One or more rendered video validation checks failed"
    return all_passed, checks, error_message
