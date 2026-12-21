from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SubscriptionEntitlements:
    """Resolved feature entitlements and limits for a workspace subscription."""

    plan: str
    status: str
    max_members: int
    features: tuple[str, ...]


PLAN_DEFINITIONS: dict[str, tuple[int, tuple[str, ...]]] = {
    "free": (
        2,
        ("discovery_basic", "scripts_basic", "data_export"),
    ),
    "creator": (
        5,
        ("discovery_basic", "scripts_basic", "data_export", "video_studio"),
    ),
    "pro": (
        15,
        (
            "discovery_basic",
            "scripts_basic",
            "data_export",
            "video_studio",
            "team_collaboration",
            "analytics_advanced",
        ),
    ),
    "agency": (
        100,
        (
            "discovery_basic",
            "scripts_basic",
            "data_export",
            "video_studio",
            "team_collaboration",
            "analytics_advanced",
            "api_access",
            "sso",
        ),
    ),
    "enterprise": (
        500,
        (
            "discovery_basic",
            "scripts_basic",
            "data_export",
            "video_studio",
            "team_collaboration",
            "analytics_advanced",
            "api_access",
            "sso",
        ),
    ),
}

ACTIVE_SUBSCRIPTION_STATUSES: frozenset[str] = frozenset({"active", "trialing"})


def resolve_subscription_entitlements(plan: str, status: str) -> SubscriptionEntitlements:
    """Resolve effective workspace entitlements from its subscription plan and status."""
    normalized_plan = plan if plan in PLAN_DEFINITIONS else "free"
    normalized_status = status or "active"

    if normalized_status not in ACTIVE_SUBSCRIPTION_STATUSES:
        return SubscriptionEntitlements(
            plan=normalized_plan,
            status=normalized_status,
            max_members=1,
            features=("data_export",),
        )

    max_members, features = PLAN_DEFINITIONS[normalized_plan]
    return SubscriptionEntitlements(
        plan=normalized_plan,
        status=normalized_status,
        max_members=max_members,
        features=features,
    )


def is_feature_entitled(plan: str, status: str, feature_key: str) -> bool:
    """Return True if the workspace subscription grants access to the given feature."""
    entitlements = resolve_subscription_entitlements(plan, status)
    return feature_key in entitlements.features
