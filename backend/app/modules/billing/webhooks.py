"""Payment-provider checkout session helpers and signature-verified webhook handlers."""

from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthenticationError
from app.modules.billing.credits import PLANS, ensure_utc, get_or_create_subscription
from app.modules.billing.models import (
    BillingInvoice,
    BillingNotification,
    BillingPayment,
    BillingWebhookEvent,
)
from app.modules.billing.schemas import PaymentWebhookPayload, PaymentWebhookResponse
from app.modules.identity.models import Workspace


def generate_invoice_number() -> str:
    """Generate a unique human-readable invoice number."""
    return f"INV-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"


def plan_price_cents(plan_id: str, billing_interval: str) -> int:
    """Return the plan price in cents for monthly or annual billing."""
    plan = PLANS[plan_id]
    if billing_interval == "annual":
        return int(plan["annual_price_cents"])
    return int(plan["monthly_price_cents"])


def sync_workspace_subscription(
    db: Session,
    workspace_id: uuid.UUID,
    plan_id: str,
    status_value: str,
    now: datetime,
) -> None:
    """Mirror subscription plan and status onto the Workspace row."""
    workspace = db.scalar(select(Workspace).where(Workspace.id == workspace_id))
    if workspace is not None:
        workspace.subscription_plan = plan_id
        workspace.subscription_status = status_value
        workspace.subscription_updated_at = now


def resolve_payment_notifications(db: Session, workspace_id: uuid.UUID, now: datetime) -> None:
    """Mark all unresolved payment-failure notifications for the workspace as resolved."""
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


def create_checkout_session(
    *,
    workspace_id: uuid.UUID,
    plan_id: str,
    billing_interval: str,
    payment_method_last4: str | None = None,
) -> dict[str, Any]:
    """Create a deterministic payment-provider checkout session descriptor."""
    session_id = f"cs_{uuid.uuid4().hex[:16]}"
    payment_id = f"pi_{uuid.uuid4().hex[:16]}"
    amount_cents = plan_price_cents(plan_id, billing_interval)
    return {
        "provider": "stripe",
        "session_id": session_id,
        "provider_payment_id": payment_id,
        "workspace_id": str(workspace_id),
        "plan_id": plan_id,
        "billing_interval": billing_interval,
        "amount_cents": amount_cents,
        "currency": "usd",
        "payment_method_last4": payment_method_last4,
    }


def build_webhook_signature(raw_body: bytes, secret: str) -> str:
    """Compute an HMAC-SHA256 signature header value for a raw webhook payload."""
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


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
        sync_workspace_subscription(db, payload.workspace_id, sub.plan_id, "past_due", now)

        failed_amount = (
            payload.amount_cents
            if payload.amount_cents is not None
            else plan_price_cents(sub.plan_id, sub.billing_interval)
        )
        invoice = BillingInvoice(
            workspace_id=payload.workspace_id,
            subscription_id=sub.id,
            invoice_number=generate_invoice_number(),
            plan_id=sub.plan_id,
            billing_interval=sub.billing_interval,
            amount_cents=failed_amount,
            currency="usd",
            status="failed",
            period_start=ensure_utc(sub.current_period_start),
            period_end=ensure_utc(sub.current_period_end),
            issued_at=now,
            paid_at=None,
            failure_reason=reason,
        )
        db.add(invoice)
        db.flush()

        db.add(
            BillingPayment(
                workspace_id=payload.workspace_id,
                subscription_id=sub.id,
                invoice_id=invoice.id,
                provider="stripe",
                provider_payment_id=payload.event_id,
                amount_cents=failed_amount,
                currency="usd",
                status="failed",
                payment_method_last4=sub.payment_method_last4,
                failure_reason=reason,
                paid_at=None,
                metadata_json={"event_type": payload.event_type},
            )
        )

        db.add(
            BillingNotification(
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
        )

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
        sync_workspace_subscription(db, payload.workspace_id, sub.plan_id, "active", now)
        resolve_payment_notifications(db, payload.workspace_id, now)

        paid_amount = (
            payload.amount_cents
            if payload.amount_cents is not None
            else plan_price_cents(sub.plan_id, sub.billing_interval)
        )
        invoice = BillingInvoice(
            workspace_id=payload.workspace_id,
            subscription_id=sub.id,
            invoice_number=generate_invoice_number(),
            plan_id=sub.plan_id,
            billing_interval=sub.billing_interval,
            amount_cents=paid_amount,
            currency="usd",
            status="paid",
            period_start=ensure_utc(sub.current_period_start),
            period_end=ensure_utc(sub.current_period_end),
            issued_at=now,
            paid_at=now,
        )
        db.add(invoice)
        db.flush()

        db.add(
            BillingPayment(
                workspace_id=payload.workspace_id,
                subscription_id=sub.id,
                invoice_id=invoice.id,
                provider="stripe",
                provider_payment_id=payload.event_id,
                amount_cents=paid_amount,
                currency="usd",
                status="succeeded",
                payment_method_last4=sub.payment_method_last4,
                paid_at=now,
                metadata_json={"event_type": payload.event_type},
            )
        )

    elif payload.event_type == "customer.subscription.deleted":
        sub.status = "canceled"
        sync_workspace_subscription(db, payload.workspace_id, sub.plan_id, "canceled", now)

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
