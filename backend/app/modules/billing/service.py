from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, AuthenticationError, NotFoundError
from app.modules.billing.models import (
    BillingInvoice,
    BillingNotification,
    BillingSubscription,
    BillingUsageRecord,
    BillingWebhookEvent,
)
from app.modules.billing.schemas import (
    BillingCheckoutRequest,
    BillingInvoiceResponse,
    BillingNotificationResponse,
    BillingPlanResponse,
    BillingRecoverRequest,
    BillingSubscriptionResponse,
    BillingUpgradeRequest,
    BillingUsageRecordResponse,
    BillingUsageSummaryResponse,
    PaymentWebhookPayload,
    PaymentWebhookResponse,
)
from app.modules.identity.models import Workspace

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


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _period_delta(billing_interval: str) -> timedelta:
    return timedelta(days=365 if billing_interval == "annual" else 30)


def _plan_price_cents(plan_id: str, billing_interval: str) -> int:
    plan = PLANS[plan_id]
    if billing_interval == "annual":
        return int(plan["annual_price_cents"])
    return int(plan["monthly_price_cents"])


def _normalize_plan_id(plan_id: str) -> str:
    if plan_id == "enterprise":
        return "agency"
    return plan_id if plan_id in PLANS else "free"


def _generate_invoice_number() -> str:
    return f"INV-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"


def list_plans() -> list[BillingPlanResponse]:
    """Return all available subscription plans."""
    return [BillingPlanResponse(**plan) for plan in PLANS.values()]


def _serialize_notification(notif: BillingNotification) -> BillingNotificationResponse:
    return BillingNotificationResponse(
        id=notif.id,
        notification_type=notif.notification_type,
        severity=notif.severity,
        title=notif.title,
        message=notif.message,
        recovery_options=list(notif.recovery_options or []),
        is_resolved=notif.is_resolved,
        resolved_at=_ensure_utc(notif.resolved_at) if notif.resolved_at else None,
        created_at=_ensure_utc(notif.created_at),
    )


def _serialize_invoice(inv: BillingInvoice) -> BillingInvoiceResponse:
    return BillingInvoiceResponse(
        id=inv.id,
        workspace_id=inv.workspace_id,
        subscription_id=inv.subscription_id,
        invoice_number=inv.invoice_number,
        plan_id=inv.plan_id,
        billing_interval=inv.billing_interval,
        amount_cents=inv.amount_cents,
        currency=inv.currency,
        status=inv.status,
        period_start=_ensure_utc(inv.period_start),
        period_end=_ensure_utc(inv.period_end),
        issued_at=_ensure_utc(inv.issued_at),
        paid_at=_ensure_utc(inv.paid_at) if inv.paid_at else None,
        failure_reason=inv.failure_reason,
    )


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

    plan_id = _normalize_plan_id(workspace.subscription_plan)
    now = datetime.now(UTC)
    sub = BillingSubscription(
        workspace_id=workspace_id,
        plan_id=plan_id,
        billing_interval="monthly",
        status=workspace.subscription_status or "active",
        monthly_credit_limit=int(PLANS[plan_id]["monthly_credit_limit"]),
        credits_used=0,
        current_period_start=now,
        current_period_end=now + _period_delta("monthly"),
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


def get_subscription_summary(db: Session, workspace_id: uuid.UUID) -> BillingSubscriptionResponse:
    """Return the workspace's current subscription, credit balance, and unresolved alerts."""
    sub = get_or_create_subscription(db, workspace_id)
    notifications = db.scalars(
        select(BillingNotification)
        .where(
            BillingNotification.workspace_id == workspace_id,
            BillingNotification.is_resolved.is_(False),
        )
        .order_by(BillingNotification.created_at.desc())
    ).all()

    plan_meta = PLANS.get(sub.plan_id, PLANS["free"])
    credits_remaining = max(0, sub.monthly_credit_limit - sub.credits_used)
    return BillingSubscriptionResponse(
        id=sub.id,
        workspace_id=sub.workspace_id,
        plan_id=sub.plan_id,
        plan_name=str(plan_meta["name"]),
        billing_interval=sub.billing_interval,
        status=sub.status,
        monthly_credit_limit=sub.monthly_credit_limit,
        credits_used=sub.credits_used,
        credits_remaining=credits_remaining,
        current_period_start=_ensure_utc(sub.current_period_start),
        current_period_end=_ensure_utc(sub.current_period_end),
        payment_method_last4=sub.payment_method_last4,
        cancel_at_period_end=sub.cancel_at_period_end,
        active_notifications=[_serialize_notification(n) for n in notifications],
    )


def _sync_workspace_subscription(
    db: Session,
    workspace_id: uuid.UUID,
    plan_id: str,
    status_value: str,
    now: datetime,
) -> None:
    workspace = db.scalar(select(Workspace).where(Workspace.id == workspace_id))
    if workspace is not None:
        workspace.subscription_plan = plan_id
        workspace.subscription_status = status_value
        workspace.subscription_updated_at = now


def _resolve_payment_notifications(db: Session, workspace_id: uuid.UUID, now: datetime) -> None:
    unresolved = db.scalars(
        select(BillingNotification).where(
            BillingNotification.workspace_id == workspace_id,
            BillingNotification.notification_type == "payment_failed",
            BillingNotification.is_resolved.is_(False),
        )
    ).all()
    for notif in unresolved:
        notif.is_resolved = True
        notif.resolved_at = now


def checkout_subscription(
    db: Session,
    workspace_id: uuid.UUID,
    payload: BillingCheckoutRequest,
) -> BillingSubscriptionResponse:
    """Complete checkout for a plan and billing interval, creating a subscription and invoice."""
    sub = get_or_create_subscription(db, workspace_id)
    now = datetime.now(UTC)
    period_end = now + _period_delta(payload.billing_interval)
    plan_meta = PLANS[payload.plan_id]

    sub.plan_id = payload.plan_id
    sub.billing_interval = payload.billing_interval
    sub.status = "active"
    sub.monthly_credit_limit = int(plan_meta["monthly_credit_limit"])
    sub.credits_used = 0
    sub.current_period_start = now
    sub.current_period_end = period_end
    sub.cancel_at_period_end = False
    if payload.payment_method_last4 is not None:
        sub.payment_method_last4 = payload.payment_method_last4
    elif sub.payment_method_last4 is None and payload.plan_id != "free":
        sub.payment_method_last4 = "4242"

    _sync_workspace_subscription(db, workspace_id, payload.plan_id, "active", now)
    _resolve_payment_notifications(db, workspace_id, now)

    invoice = BillingInvoice(
        workspace_id=workspace_id,
        subscription_id=sub.id,
        invoice_number=_generate_invoice_number(),
        plan_id=payload.plan_id,
        billing_interval=payload.billing_interval,
        amount_cents=_plan_price_cents(payload.plan_id, payload.billing_interval),
        currency="usd",
        status="paid",
        period_start=now,
        period_end=period_end,
        issued_at=now,
        paid_at=now,
    )
    db.add(invoice)

    from app.modules.notifications.service import emit_notification

    emit_notification(
        db,
        event_type="subscription_changed",
        title=f"Subscription active: {plan_meta['name']} plan",
        message=(
            f"Your workspace subscription is now on the {plan_meta['name']} "
            f"({payload.billing_interval}) plan with {sub.monthly_credit_limit} monthly credits."
        ),
        workspace_id=workspace_id,
        action_url="/billing",
        metadata={"plan_id": payload.plan_id, "billing_interval": payload.billing_interval},
        commit=False,
    )
    db.commit()
    return get_subscription_summary(db, workspace_id)


def upgrade_subscription(
    db: Session,
    workspace_id: uuid.UUID,
    payload: BillingUpgradeRequest,
) -> BillingSubscriptionResponse:
    """Upgrade or downgrade an existing subscription and update the billing period."""
    sub = get_or_create_subscription(db, workspace_id)
    now = datetime.now(UTC)
    interval = payload.billing_interval or sub.billing_interval
    period_end = now + _period_delta(interval)
    plan_meta = PLANS[payload.plan_id]

    sub.plan_id = payload.plan_id
    sub.billing_interval = interval
    sub.status = "active"
    sub.monthly_credit_limit = int(plan_meta["monthly_credit_limit"])
    sub.current_period_start = now
    sub.current_period_end = period_end
    sub.cancel_at_period_end = False

    _sync_workspace_subscription(db, workspace_id, payload.plan_id, "active", now)
    _resolve_payment_notifications(db, workspace_id, now)

    invoice = BillingInvoice(
        workspace_id=workspace_id,
        subscription_id=sub.id,
        invoice_number=_generate_invoice_number(),
        plan_id=payload.plan_id,
        billing_interval=interval,
        amount_cents=_plan_price_cents(payload.plan_id, interval),
        currency="usd",
        status="paid",
        period_start=now,
        period_end=period_end,
        issued_at=now,
        paid_at=now,
    )
    db.add(invoice)

    from app.modules.notifications.service import emit_notification

    emit_notification(
        db,
        event_type="subscription_changed",
        title=f"Subscription updated to {plan_meta['name']}",
        message=(
            f"Your workspace plan has been updated to {plan_meta['name']} ({interval}) "
            f"with {sub.monthly_credit_limit} monthly credits."
        ),
        workspace_id=workspace_id,
        action_url="/billing",
        metadata={"plan_id": payload.plan_id, "billing_interval": interval},
        commit=False,
    )
    db.commit()
    return get_subscription_summary(db, workspace_id)


def list_invoices(db: Session, workspace_id: uuid.UUID) -> list[BillingInvoiceResponse]:
    """Return workspace invoices ordered newest first."""
    invoices = db.scalars(
        select(BillingInvoice)
        .where(BillingInvoice.workspace_id == workspace_id)
        .order_by(BillingInvoice.issued_at.desc())
    ).all()
    return [_serialize_invoice(inv) for inv in invoices]


def list_notifications(db: Session, workspace_id: uuid.UUID) -> list[BillingNotificationResponse]:
    """Return billing notifications for the workspace."""
    notifications = db.scalars(
        select(BillingNotification)
        .where(BillingNotification.workspace_id == workspace_id)
        .order_by(BillingNotification.created_at.desc())
    ).all()
    return [_serialize_notification(n) for n in notifications]


def verify_webhook_signature(raw_body: bytes, signature_header: str | None, secret: str) -> None:
    """Verify HMAC-SHA256 webhook signature using constant-time comparison."""
    if not signature_header:
        raise AuthenticationError(
            "Missing webhook signature header",
            code="INVALID_WEBHOOK_SIGNATURE",
        )
    provided = signature_header.strip()
    if provided.startswith("sha256="):
        provided = provided[len("sha256=") :]
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(provided, expected):
        raise AuthenticationError(
            "Invalid webhook signature",
            code="INVALID_WEBHOOK_SIGNATURE",
        )


def process_payment_webhook(db: Session, payload: PaymentWebhookPayload) -> PaymentWebhookResponse:
    """Handle a signature-verified payment webhook idempotently."""
    existing_event = db.scalar(
        select(BillingWebhookEvent).where(BillingWebhookEvent.external_event_id == payload.event_id)
    )
    if existing_event is not None:
        sub = get_or_create_subscription(db, payload.workspace_id)
        return PaymentWebhookResponse(
            received=True,
            event_id=payload.event_id,
            event_type=payload.event_type,
            duplicate=True,
            subscription_status=sub.status,
        )

    sub = get_or_create_subscription(db, payload.workspace_id)
    now = datetime.now(UTC)

    if payload.event_type == "invoice.payment_failed":
        reason = payload.failure_reason or "Payment method was declined."
        sub.status = "past_due"
        _sync_workspace_subscription(db, payload.workspace_id, sub.plan_id, "past_due", now)

        failed_amount = (
            payload.amount_cents
            if payload.amount_cents is not None
            else _plan_price_cents(sub.plan_id, sub.billing_interval)
        )
        invoice = BillingInvoice(
            workspace_id=payload.workspace_id,
            subscription_id=sub.id,
            invoice_number=_generate_invoice_number(),
            plan_id=sub.plan_id,
            billing_interval=sub.billing_interval,
            amount_cents=failed_amount,
            currency="usd",
            status="failed",
            period_start=_ensure_utc(sub.current_period_start),
            period_end=_ensure_utc(sub.current_period_end),
            issued_at=now,
            paid_at=None,
            failure_reason=reason,
        )
        db.add(invoice)

        notification = BillingNotification(
            workspace_id=payload.workspace_id,
            notification_type="payment_failed",
            severity="error",
            title="Payment failed — action required",
            message=(
                f"Your {PLANS.get(sub.plan_id, PLANS['free'])['name']} subscription renewal "
                f"failed ({reason}). Choose a recovery option to avoid losing access."
            ),
            recovery_options=["retry_payment", "update_payment_method", "downgrade_to_free"],
            is_resolved=False,
        )
        db.add(notification)

        from app.modules.notifications.service import emit_notification

        emit_notification(
            db,
            event_type="subscription_changed",
            title="Payment failed — action required",
            message=(
                f"Your {PLANS.get(sub.plan_id, PLANS['free'])['name']} subscription renewal "
                f"failed ({reason})."
            ),
            workspace_id=payload.workspace_id,
            action_url="/billing",
            metadata={"event_type": payload.event_type, "reason": reason},
            commit=False,
        )

    elif payload.event_type == "invoice.payment_succeeded":
        sub.status = "active"
        _sync_workspace_subscription(db, payload.workspace_id, sub.plan_id, "active", now)
        _resolve_payment_notifications(db, payload.workspace_id, now)

        paid_amount = (
            payload.amount_cents
            if payload.amount_cents is not None
            else _plan_price_cents(sub.plan_id, sub.billing_interval)
        )
        invoice = BillingInvoice(
            workspace_id=payload.workspace_id,
            subscription_id=sub.id,
            invoice_number=_generate_invoice_number(),
            plan_id=sub.plan_id,
            billing_interval=sub.billing_interval,
            amount_cents=paid_amount,
            currency="usd",
            status="paid",
            period_start=_ensure_utc(sub.current_period_start),
            period_end=_ensure_utc(sub.current_period_end),
            issued_at=now,
            paid_at=now,
        )
        db.add(invoice)

    elif payload.event_type == "customer.subscription.deleted":
        sub.status = "canceled"
        _sync_workspace_subscription(db, payload.workspace_id, sub.plan_id, "canceled", now)

    webhook_event = BillingWebhookEvent(
        external_event_id=payload.event_id,
        event_type=payload.event_type,
        workspace_id=payload.workspace_id,
        payload=payload.model_dump(mode="json"),
        processed_at=now,
    )
    db.add(webhook_event)
    db.commit()
    return PaymentWebhookResponse(
        received=True,
        event_id=payload.event_id,
        event_type=payload.event_type,
        duplicate=False,
        subscription_status=sub.status,
    )


def recover_failed_payment(
    db: Session,
    workspace_id: uuid.UUID,
    payload: BillingRecoverRequest,
) -> BillingSubscriptionResponse:
    """Apply a user-selected recovery option after a failed payment."""
    sub = get_or_create_subscription(db, workspace_id)
    now = datetime.now(UTC)

    if payload.action == "downgrade_to_free":
        sub.plan_id = "free"
        sub.status = "active"
        sub.monthly_credit_limit = int(PLANS["free"]["monthly_credit_limit"])
        _sync_workspace_subscription(db, workspace_id, "free", "active", now)
    else:
        if payload.payment_method_last4:
            sub.payment_method_last4 = payload.payment_method_last4
        sub.status = "active"
        _sync_workspace_subscription(db, workspace_id, sub.plan_id, "active", now)
        failed_invoice = db.scalar(
            select(BillingInvoice)
            .where(
                BillingInvoice.workspace_id == workspace_id,
                BillingInvoice.status == "failed",
            )
            .order_by(BillingInvoice.issued_at.desc())
        )
        if failed_invoice is not None:
            failed_invoice.status = "paid"
            failed_invoice.paid_at = now
            failed_invoice.failure_reason = None

    _resolve_payment_notifications(db, workspace_id, now)
    db.commit()
    return get_subscription_summary(db, workspace_id)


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
    """Record per-operation AI usage and estimated USD cost, and deduct workspace credits."""
    sub = get_or_create_subscription(db, workspace_id)
    sub.credits_used = sub.credits_used + credits_charged

    record = BillingUsageRecord(
        workspace_id=workspace_id,
        user_id=user_id,
        operation_type=operation_type,
        resource_id=resource_id,
        model_name=model_name,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        credits_charged=credits_charged,
        estimated_cost_usd=round(float(estimated_cost_usd), 6),
        metadata_json=metadata_json or {},
    )
    db.add(record)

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
        period_start=_ensure_utc(sub.current_period_start),
        period_end=_ensure_utc(sub.current_period_end),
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
                created_at=_ensure_utc(r.created_at),
            )
            for r in records
        ],
    )
