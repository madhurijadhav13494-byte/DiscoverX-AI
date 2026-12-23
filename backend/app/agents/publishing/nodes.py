from __future__ import annotations

from app.agents.publishing.state import PublishingGraphState
from app.modules.social.platform_adapters import (
    build_compatibility_report,
    generate_platform_caption_and_hashtags,
    prepare_platform_thumbnail,
)


def validate_compatibility_node(state: PublishingGraphState) -> PublishingGraphState:
    """Validate video format, duration, render output, and OAuth publish scopes."""
    video_job = state["video_job"]
    account = state["account"]
    scheduled_for = state.get("scheduled_for")

    report, capabilities_used, selected_ratio = build_compatibility_report(
        video_job=video_job,
        account=account,
        scheduled_for=scheduled_for,
    )
    failed_checks = [c["check"] for c in report["checks"] if not c["passed"]]
    return {
        **state,
        "compatibility_report": report,
        "capabilities_used": capabilities_used,
        "selected_ratio": selected_ratio,
        "compatible": bool(report["compatible"]),
        "failed_checks": failed_checks,
    }


def prepare_metadata_node(state: PublishingGraphState) -> PublishingGraphState:
    """Generate platform-specific caption, hashtags, and thumbnail metadata."""
    if not state.get("compatible", False):
        return state

    video_job = state["video_job"]
    account = state["account"]

    prepared_caption, prepared_hashtags = generate_platform_caption_and_hashtags(
        platform=account.platform,
        video_title=video_job.title,
        scene_plan=list(video_job.scene_plan or []),
        caption_override=state.get("caption_override"),
        hashtags_override=state.get("hashtags_override"),
    )
    prepared_thumbnail = prepare_platform_thumbnail(
        platform=account.platform,
        video_job=video_job,
        selected_ratio=state.get("selected_ratio"),
        thumbnail_title=state.get("thumbnail_title"),
    )
    return {
        **state,
        "prepared_caption": prepared_caption,
        "prepared_hashtags": prepared_hashtags,
        "prepared_thumbnail": prepared_thumbnail,
    }


def enforce_approval_gate_node(state: PublishingGraphState) -> PublishingGraphState:
    """Enforce explicit human approval before any post can be scheduled or published."""
    return {
        **state,
        "approval_status": "pending_approval",
        "status": "pending_approval",
        "requires_approval": True,
    }
