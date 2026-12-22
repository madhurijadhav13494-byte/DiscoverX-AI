"""Server-side credit enforcement and per-operation AI usage/cost recording."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.db.session import get_db
from app.modules.billing.models import (
    BillingSubscription,
    BillingUsageRecord,
    BillingUsageTransaction,
)
from app.modules.billing.schemas import BillingUsageRecordResponse, BillingUsageSummaryResponse
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.models import Workspace
from app.modules.identity.schemas import AuthContext

PLANS: dict[str, dict[str, Any]] = {
    "free": {
        "id": "free",
        "name": "Free",
        "description": "Get started with core discovery and script workflows.",
        "monthly_price_cents": 0,
        "annual_price_cents": 0,
        "monthly_credit_limit": 100,
        "max_members": 2,
        "features": ["discovery_basic", "scripts_basic", "data_export"],
    },
    "creator": {
        "id": "creator",
        "name": "Creator",
        "description": "Solo creators producing regular short-form video content.",
        "monthly_price_cents": 2900,
        "annual_price_cents": 29000,
        "monthly_credit_limit": 1000,
        "max_members": 5,
        "features": ["discovery_basic", "scripts_basic", "data_export", "video_studio"],
    },
    "pro": {
        "id": "pro",
        "name": "Pro",
        "description": "Growing teams with advanced analytics and collaboration.",
        "monthly_price_cents": 7900,
        "annual_price_cents": 79000,
        "monthly_credit_limit": 5000,
        "max_members": 15,
        "features": [
            "discovery_basic",
            "scripts_basic",
            "data_export",
            "video_studio",
            "team_collaboration",
            "analytics_advanced",
        ],
    },
    "agency": {
        "id": "agency",
        "name": "Agency",
        "description": "High-volume agencies with API access and SSO.",
        "monthly_price_cents": 19900,
        "annual_price_cents": 199000,
        "monthly_credit_limit": 25000,
        "max_members": 100,
        "features": [
            "discovery_basic",
            "scripts_basic",
            "data_export",
            "video_studio",
            "team_collaboration",
            "analytics_advanced",
            "api_access",
            "sso",
        ],
    },
}

OPERATION_CREDIT_COSTS: dict[str, int] = {
    "research_report": 15,
    "research_followup": 10,
    "script_generation": 10,
    "script_regeneration": 5,
    "script_translation": 5,
    "video_generation_template": 25,
    "video_generation_generative_ai": 50,
}


def ensure_utc(dt: datetime) -> datetime:
    """Normalize a datetime to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def normalize_plan_id(plan_id: str) -> str:
    """Normalize a plan identifier, defaulting unknown values to free."""
    candidate = (plan_id or "free").strip().lower()
    return candidate if candidate in PLANS else "free"


def get_or_create_subscription(db: Session, workspace_id: uuid.UUID) -> BillingSubscription:
    """Fetch the workspace's BillingSubscription, initializing from Workspace defaults if absent."""
    sub = db.scalar(
        select(BillingSubscription).where(BillingSubscription.workspace_id == workspace_id)
    )
    if sub is not None:
        return sub

    workspace = db.scalar(select(Workspace).where(Workspace.id == workspace_id))
    if workspace is None:
        raise NotFoundError("Workspace not found")

    plan_id = normalize_plan_id(workspace.subscription_plan)
    now = datetime.now(UTC)
    sub = BillingSubscription(
        workspace_id=workspace_id,
        plan_id=plan_id,
        billing_interval="monthly",
        status=workspace.subscription_status or "active",
        monthly_credit_limit=int(PLANS[plan_id]["monthly_credit_limit"]),
        credits_used=0,
        current_period_start=now,
        current_period_end=now + timedelta(days=30),
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


def enforce_credits(
    db: Session,
    workspace_id: uuid.UUID,
    required_credits: int,
    operation_type: str,
) -> BillingSubscription:
    """Ensure the workspace subscription is active and has enough remaining credits."""
    sub = get_or_create_subscription(db, workspace_id)
    if sub.status in ("past_due", "canceled") and required_credits > 0:
        raise AppError(
            f"Workspace subscription is {sub.status}. Please resolve your billing status "
            f"before running {operation_type}.",
            code="SUBSCRIPTION_INACTIVE",
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            details={
                "subscription_status": sub.status,
                "operation_type": operation_type,
            },
        )

    remaining = max(0, sub.monthly_credit_limit - sub.credits_used)
    if required_credits > remaining:
        plan_name = PLANS.get(sub.plan_id, PLANS["free"])["name"]
        raise AppError(
            f"Insufficient AI credits for {operation_type}: requires {required_credits} "
            f"credits, but {remaining} of {sub.monthly_credit_limit} credits remain on the "
            f"{plan_name} plan. Upgrade your plan or wait for the next billing cycle.",
            code="INSUFFICIENT_CREDITS",
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            details={
                "required_credits": required_credits,
                "credits_remaining": remaining,
                "monthly_credit_limit": sub.monthly_credit_limit,
                "plan_id": sub.plan_id,
                "operation_type": operation_type,
            },
        )
    return sub


def require_credits(
    operation_type: str,
    required_credits: int | None = None,
) -> Callable[..., BillingSubscription]:
    """FastAPI dependency factory that enforces workspace credits before an endpoint runs."""
    cost = (
        required_credits
        if required_credits is not None
        else OPERATION_CREDIT_COSTS.get(operation_type, 0)
    )

    def _dependency(
        context: Annotated[AuthContext, Depends(get_workspace_context)],
        db: Annotated[Session, Depends(get_db)],
    ) -> BillingSubscription:
        return enforce_credits(
            db,
            workspace_id=context.workspace_id,
            required_credits=cost,
            operation_type=operation_type,
        )

    return _dependency


def record_ai_usage(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    operation_type: str,
    resource_id: str | None,
    model_name: str | None,
    input_tokens: int,
    output_tokens: int,
    credits_charged: int,
    estimated_cost_usd: float,
    metadata_json: dict[str, Any] | None = None,
    commit: bool = True,
) -> BillingUsageRecord:
    """Record per-operation AI usage, estimated USD cost, and ledger transaction."""
    sub = get_or_create_subscription(db, workspace_id)
    sub.credits_used = sub.credits_used + credits_charged
    remaining_after = max(0, sub.monthly_credit_limit - sub.credits_used)
    rounded_cost = round(float(estimated_cost_usd), 6)

    record = BillingUsageRecord(
        workspace_id=workspace_id,
        user_id=user_id,
        operation_type=operation_type,
        resource_id=resource_id,
        model_name=model_name,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        credits_charged=credits_charged,
        estimated_cost_usd=rounded_cost,
        metadata_json=metadata_json or {},
    )
    db.add(record)
    db.flush()

    tx = BillingUsageTransaction(
        workspace_id=workspace_id,
        subscription_id=sub.id,
        usage_record_id=record.id,
        user_id=user_id,
        transaction_type="debit",
        operation_type=operation_type,
        credits_delta=-credits_charged,
        balance_after=remaining_after,
        estimated_cost_usd=rounded_cost,
        description=f"{operation_type} ({credits_charged} credits)",
        metadata_json=metadata_json or {},
    )
    db.add(tx)

    if sub.monthly_credit_limit > 0 and credits_charged > 0:
        prev_used = sub.credits_used - credits_charged
        ratio_now = sub.credits_used / sub.monthly_credit_limit
        ratio_prev = prev_used / sub.monthly_credit_limit
        if (ratio_prev < 0.8 <= ratio_now) or (ratio_prev < 1.0 <= ratio_now):
            from app.modules.notifications.service import emit_notification

            pct = min(100, int(round(ratio_now * 100)))
            emit_notification(
                db,
                event_type="credit_warning",
                title=f"AI credit usage at {pct}%",
                message=(
                    f"Workspace has used {sub.credits_used} of {sub.monthly_credit_limit} "
                    f"monthly AI credits ({pct}%)."
                ),
                user_id=user_id,
                workspace_id=workspace_id,
                action_url="/billing",
                metadata={
                    "credits_used": sub.credits_used,
                    "monthly_credit_limit": sub.monthly_credit_limit,
                    "percent_used": pct,
                },
                commit=False,
            )

    if commit:
        db.commit()
        db.refresh(record)
    else:
        db.flush()
    return record


def get_usage_summary(db: Session, workspace_id: uuid.UUID) -> BillingUsageSummaryResponse:
    """Return workspace credit balance, total estimated cost, and per-operation usage log."""
    sub = get_or_create_subscription(db, workspace_id)
    records = db.scalars(
        select(BillingUsageRecord)
        .where(BillingUsageRecord.workspace_id == workspace_id)
        .order_by(BillingUsageRecord.created_at.desc())
        .limit(100)
    ).all()

    total_cost = round(sum(float(r.estimated_cost_usd) for r in records), 6)
    credits_remaining = max(0, sub.monthly_credit_limit - sub.credits_used)
    return BillingUsageSummaryResponse(
        workspace_id=workspace_id,
        plan_id=sub.plan_id,
        status=sub.status,
        monthly_credit_limit=sub.monthly_credit_limit,
        credits_used=sub.credits_used,
        credits_remaining=credits_remaining,
        total_estimated_cost_usd=total_cost,
        period_start=ensure_utc(sub.current_period_start),
        period_end=ensure_utc(sub.current_period_end),
        records=[
            BillingUsageRecordResponse(
                id=r.id,
                operation_type=r.operation_type,
                resource_id=r.resource_id,
                model_name=r.model_name,
                input_tokens=r.input_tokens,
                output_tokens=r.output_tokens,
                credits_charged=r.credits_charged,
                estimated_cost_usd=r.estimated_cost_usd,
                created_at=ensure_utc(r.created_at),
            )
            for r in records
        ],
    )
