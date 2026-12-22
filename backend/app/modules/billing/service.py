from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import cast

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.billing.credits import (
    OPERATION_CREDIT_COSTS,
    PLANS,
    enforce_credits,
    ensure_utc,
    get_or_create_subscription,
    get_usage_summary,
    record_ai_usage,
)
from app.modules.billing.models import (
    BillingInvoice,
    BillingNotification,
    BillingPayment,
    BillingPlan,
)
from app.modules.billing.schemas import (
    BillingCheckoutRequest,
    BillingInvoiceResponse,
    BillingNotificationResponse,
    BillingPlanResponse,
    BillingRecoverRequest,
    BillingSubscriptionResponse,
    BillingUpgradeRequest,
    PlanId,
)
from app.modules.billing.webhooks import (
    create_checkout_session,
    generate_invoice_number,
    plan_price_cents,
    process_payment_webhook,
    resolve_payment_notifications,
    sync_workspace_subscription,
    verify_webhook_signature,
)

__all__ = [
    "OPERATION_CREDIT_COSTS",
    "PLANS",
    "checkout_subscription",
    "enforce_credits",
    "ensure_billing_plans_seeded",
    "get_or_create_subscription",
    "get_subscription_summary",
    "get_usage_summary",
    "list_invoices",
    "list_notifications",
    "list_plans",
    "process_payment_webhook",
    "record_ai_usage",
    "recover_failed_payment",
    "upgrade_subscription",
    "verify_webhook_signature",
]


def _period_delta(billing_interval: str) -> timedelta:
    return timedelta(days=365 if billing_interval == "annual" else 30)


def ensure_billing_plans_seeded(db: Session) -> list[BillingPlan]:
    """Idempotently seed Free, Creator, Pro, and Agency plans into billing_plans."""
    existing = db.scalars(select(BillingPlan).order_by(BillingPlan.sort_order.asc())).all()
    existing_ids = {p.id for p in existing}
    ordered_ids = ["free", "creator", "pro", "agency"]
    added = False
    for sort_order, plan_id in enumerate(ordered_ids):
        if plan_id in existing_ids:
            continue
        meta = PLANS[plan_id]
        db.add(
            BillingPlan(
                id=plan_id,
                name=str(meta["name"]),
                description=str(meta["description"]),
                monthly_price_cents=int(meta["monthly_price_cents"]),
                annual_price_cents=int(meta["annual_price_cents"]),
                monthly_credit_limit=int(meta["monthly_credit_limit"]),
                max_members=int(meta["max_members"]),
                features=list(meta["features"]),
                is_active=True,
                sort_order=sort_order,
            )
        )
        added = True
    if added:
        db.commit()
        existing = db.scalars(select(BillingPlan).order_by(BillingPlan.sort_order.asc())).all()
    return list(existing)


def list_plans(db: Session | None = None) -> list[BillingPlanResponse]:
    """Return available subscription plans ordered from Free to Agency."""
    if db is not None:
        rows = ensure_billing_plans_seeded(db)
        return [
            BillingPlanResponse(
                id=cast(PlanId, row.id),
                name=row.name,
                description=row.description,
                monthly_price_cents=row.monthly_price_cents,
                annual_price_cents=row.annual_price_cents,
                monthly_credit_limit=row.monthly_credit_limit,
                max_members=row.max_members,
                features=list(row.features),
            )
            for row in rows
            if row.is_active
        ]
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
        resolved_at=ensure_utc(notif.resolved_at) if notif.resolved_at else None,
        created_at=ensure_utc(notif.created_at),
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
        period_start=ensure_utc(inv.period_start),
        period_end=ensure_utc(inv.period_end),
        issued_at=ensure_utc(inv.issued_at),
        paid_at=ensure_utc(inv.paid_at) if inv.paid_at else None,
        failure_reason=inv.failure_reason,
    )


def get_subscription_summary(db: Session, workspace_id: uuid.UUID) -> BillingSubscriptionResponse:
    """Return the workspace's current subscription, credit balance, and unresolved alerts."""
    ensure_billing_plans_seeded(db)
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
        current_period_start=ensure_utc(sub.current_period_start),
        current_period_end=ensure_utc(sub.current_period_end),
        payment_method_last4=sub.payment_method_last4,
        cancel_at_period_end=sub.cancel_at_period_end,
        active_notifications=[_serialize_notification(n) for n in notifications],
    )


def checkout_subscription(
    db: Session,
    workspace_id: uuid.UUID,
    payload: BillingCheckoutRequest,
) -> BillingSubscriptionResponse:
    """Complete checkout for a plan and billing interval, recording invoice and payment."""
    ensure_billing_plans_seeded(db)
    sub = get_or_create_subscription(db, workspace_id)
    now = datetime.now(UTC)
    period_end = now + _period_delta(payload.billing_interval)
    plan_meta = PLANS[payload.plan_id]

    session_info = create_checkout_session(
        workspace_id=workspace_id,
        plan_id=payload.plan_id,
        billing_interval=payload.billing_interval,
        payment_method_last4=payload.payment_method_last4,
    )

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

    sync_workspace_subscription(db, workspace_id, payload.plan_id, "active", now)
    resolve_payment_notifications(db, workspace_id, now)

    amount_cents = plan_price_cents(payload.plan_id, payload.billing_interval)
    invoice = BillingInvoice(
        workspace_id=workspace_id,
        subscription_id=sub.id,
        invoice_number=generate_invoice_number(),
        plan_id=payload.plan_id,
        billing_interval=payload.billing_interval,
        amount_cents=amount_cents,
        currency="usd",
        status="paid",
        period_start=now,
        period_end=period_end,
        issued_at=now,
        paid_at=now,
    )
    db.add(invoice)
    db.flush()

    db.add(
        BillingPayment(
            workspace_id=workspace_id,
            subscription_id=sub.id,
            invoice_id=invoice.id,
            provider=str(session_info["provider"]),
            provider_payment_id=str(session_info["provider_payment_id"]),
            amount_cents=amount_cents,
            currency="usd",
            status="succeeded",
            payment_method_last4=sub.payment_method_last4,
            paid_at=now,
            metadata_json={"session_id": session_info["session_id"], "flow": "checkout"},
        )
    )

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
    ensure_billing_plans_seeded(db)
    sub = get_or_create_subscription(db, workspace_id)
    now = datetime.now(UTC)
    interval = payload.billing_interval or sub.billing_interval
    period_end = now + _period_delta(interval)
    plan_meta = PLANS[payload.plan_id]

    session_info = create_checkout_session(
        workspace_id=workspace_id,
        plan_id=payload.plan_id,
        billing_interval=interval,
        payment_method_last4=sub.payment_method_last4,
    )

    sub.plan_id = payload.plan_id
    sub.billing_interval = interval
    sub.status = "active"
    sub.monthly_credit_limit = int(plan_meta["monthly_credit_limit"])
    sub.current_period_start = now
    sub.current_period_end = period_end
    sub.cancel_at_period_end = False

    sync_workspace_subscription(db, workspace_id, payload.plan_id, "active", now)
    resolve_payment_notifications(db, workspace_id, now)

    amount_cents = plan_price_cents(payload.plan_id, interval)
    invoice = BillingInvoice(
        workspace_id=workspace_id,
        subscription_id=sub.id,
        invoice_number=generate_invoice_number(),
        plan_id=payload.plan_id,
        billing_interval=interval,
        amount_cents=amount_cents,
        currency="usd",
        status="paid",
        period_start=now,
        period_end=period_end,
        issued_at=now,
        paid_at=now,
    )
    db.add(invoice)
    db.flush()

    db.add(
        BillingPayment(
            workspace_id=workspace_id,
            subscription_id=sub.id,
            invoice_id=invoice.id,
            provider=str(session_info["provider"]),
            provider_payment_id=str(session_info["provider_payment_id"]),
            amount_cents=amount_cents,
            currency="usd",
            status="succeeded",
            payment_method_last4=sub.payment_method_last4,
            paid_at=now,
            metadata_json={"session_id": session_info["session_id"], "flow": "upgrade"},
        )
    )

    from app.modules.notifications.service import emit_notification

    emit_notification(
        db,
        event_type="subscription_changed",
        title=f"Plan updated: {plan_meta['name']}",
        message=(
            f"Workspace plan updated to {plan_meta['name']} ({interval}) with "
            f"{sub.monthly_credit_limit} monthly credits."
        ),
        workspace_id=workspace_id,
        action_url="/billing",
        metadata={"plan_id": payload.plan_id, "billing_interval": interval},
        commit=False,
    )
    db.commit()
    return get_subscription_summary(db, workspace_id)


def list_invoices(db: Session, workspace_id: uuid.UUID) -> list[BillingInvoiceResponse]:
    """List invoices for the workspace ordered newest first."""
    invoices = db.scalars(
        select(BillingInvoice)
        .where(BillingInvoice.workspace_id == workspace_id)
        .order_by(BillingInvoice.issued_at.desc())
    ).all()
    return [_serialize_invoice(inv) for inv in invoices]


def list_notifications(db: Session, workspace_id: uuid.UUID) -> list[BillingNotificationResponse]:
    """List billing notifications for the workspace ordered newest first."""
    notifications = db.scalars(
        select(BillingNotification)
        .where(BillingNotification.workspace_id == workspace_id)
        .order_by(BillingNotification.created_at.desc())
    ).all()
    return [_serialize_notification(n) for n in notifications]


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
        sync_workspace_subscription(db, workspace_id, "free", "active", now)
    else:
        if payload.payment_method_last4:
            sub.payment_method_last4 = payload.payment_method_last4
        sub.status = "active"
        sync_workspace_subscription(db, workspace_id, sub.plan_id, "active", now)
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
            db.add(
                BillingPayment(
                    workspace_id=workspace_id,
                    subscription_id=sub.id,
                    invoice_id=failed_invoice.id,
                    provider="stripe",
                    provider_payment_id=f"pi_rec_{uuid.uuid4().hex[:12]}",
                    amount_cents=failed_invoice.amount_cents,
                    currency=failed_invoice.currency,
                    status="succeeded",
                    payment_method_last4=sub.payment_method_last4,
                    paid_at=now,
                    metadata_json={"flow": "recovery", "action": payload.action},
                )
            )

    resolve_payment_notifications(db, workspace_id, now)
    db.commit()
    return get_subscription_summary(db, workspace_id)
