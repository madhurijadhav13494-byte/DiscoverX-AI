from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BadRequestError
from app.db.session import get_db
from app.modules.billing.credits import get_usage_summary
from app.modules.billing.schemas import (
    BillingCheckoutRequest,
    BillingInvoiceResponse,
    BillingNotificationResponse,
    BillingPlanResponse,
    BillingRecoverRequest,
    BillingSubscriptionResponse,
    BillingUpgradeRequest,
    BillingUsageSummaryResponse,
    PaymentWebhookPayload,
    PaymentWebhookResponse,
)
from app.modules.billing.service import (
    checkout_subscription,
    get_subscription_summary,
    list_invoices,
    list_notifications,
    list_plans,
    recover_failed_payment,
    upgrade_subscription,
)
from app.modules.billing.webhooks import process_payment_webhook, verify_webhook_signature
from app.modules.identity.dependencies import get_workspace_context, require_roles
from app.modules.identity.schemas import AuthContext

router = APIRouter(prefix="/api/v1/billing", tags=["billing"])


@router.get("/plans", response_model=list[BillingPlanResponse])
def get_billing_plans_endpoint(
    db: Annotated[Session, Depends(get_db)],
) -> list[BillingPlanResponse]:
    """List available subscription plans (Free, Creator, Pro, Agency) with pricing and credits."""
    return list_plans(db)


@router.get("/subscription", response_model=BillingSubscriptionResponse)
def get_billing_subscription_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> BillingSubscriptionResponse:
    """Return the active workspace's subscription, credit balance, and billing alerts."""
    return get_subscription_summary(db, context.workspace_id)


@router.post(
    "/checkout",
    response_model=BillingSubscriptionResponse,
    status_code=status.HTTP_201_CREATED,
)
def billing_checkout_endpoint(
    payload: BillingCheckoutRequest,
    context: Annotated[AuthContext, Depends(require_roles("owner", "admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> BillingSubscriptionResponse:
    """Complete monthly or annual checkout for a plan and generate an invoice."""
    return checkout_subscription(db, context.workspace_id, payload)


@router.post("/upgrade", response_model=BillingSubscriptionResponse)
def billing_upgrade_endpoint(
    payload: BillingUpgradeRequest,
    context: Annotated[AuthContext, Depends(require_roles("owner", "admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> BillingSubscriptionResponse:
    """Upgrade or downgrade the workspace's subscription plan and billing period."""
    return upgrade_subscription(db, context.workspace_id, payload)


@router.get("/invoices", response_model=list[BillingInvoiceResponse])
def get_billing_invoices_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[BillingInvoiceResponse]:
    """List invoices for the active workspace."""
    return list_invoices(db, context.workspace_id)


@router.get("/usage", response_model=BillingUsageSummaryResponse)
def get_billing_usage_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> BillingUsageSummaryResponse:
    """Return workspace credit balance, total estimated cost, and per-operation AI usage."""
    return get_usage_summary(db, context.workspace_id)


@router.get("/notifications", response_model=list[BillingNotificationResponse])
def get_billing_notifications_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[BillingNotificationResponse]:
    """List billing alerts and failed-payment recovery notifications."""
    return list_notifications(db, context.workspace_id)


@router.post("/recover", response_model=BillingSubscriptionResponse)
def recover_billing_payment_endpoint(
    payload: BillingRecoverRequest,
    context: Annotated[AuthContext, Depends(require_roles("owner", "admin"))],
    db: Annotated[Session, Depends(get_db)],
) -> BillingSubscriptionResponse:
    """Recover from a failed payment (retry payment, update payment method, or downgrade)."""
    return recover_failed_payment(db, context.workspace_id, payload)


@router.post("/webhooks/payment", response_model=PaymentWebhookResponse)
async def payment_webhook_endpoint(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_billing_signature: Annotated[str | None, Header(alias="X-Billing-Signature")] = None,
) -> PaymentWebhookResponse:
    """Process a signature-verified payment provider webhook event."""
    raw_body = await request.body()
    verify_webhook_signature(raw_body, x_billing_signature, settings.billing_webhook_secret)
    try:
        payload = PaymentWebhookPayload.model_validate_json(raw_body)
    except ValidationError as exc:
        raise BadRequestError(
            "Invalid webhook payload",
            details={"errors": exc.errors()},
        ) from exc
    return process_payment_webhook(db, payload)
