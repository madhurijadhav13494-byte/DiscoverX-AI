from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

PlanId = Literal["free", "creator", "pro", "agency"]
BillingInterval = Literal["monthly", "annual"]
RecoveryAction = Literal["retry_payment", "update_payment_method", "downgrade_to_free"]


class BillingPlanResponse(BaseModel):
    """Public plan definition with pricing, credit allowance, and entitlements."""

    id: PlanId
    name: str
    description: str
    monthly_price_cents: int
    annual_price_cents: int
    monthly_credit_limit: int
    max_members: int
    features: list[str]


class BillingCheckoutRequest(BaseModel):
    """Request to subscribe to a plan via checkout."""

    plan_id: PlanId
    billing_interval: BillingInterval = "monthly"
    payment_method_last4: str | None = Field(default=None, min_length=4, max_length=4)


class BillingUpgradeRequest(BaseModel):
    """Request to upgrade or downgrade an existing subscription."""

    plan_id: PlanId
    billing_interval: BillingInterval | None = None


class BillingRecoverRequest(BaseModel):
    """Request to recover from a failed payment state."""

    action: RecoveryAction
    payment_method_last4: str | None = Field(default=None, min_length=4, max_length=4)


class BillingNotificationResponse(BaseModel):
    """Billing alert or failed-payment recovery notification."""

    id: uuid.UUID
    notification_type: str
    severity: str
    title: str
    message: str
    recovery_options: list[str]
    is_resolved: bool
    resolved_at: datetime | None = None
    created_at: datetime


class BillingSubscriptionResponse(BaseModel):
    """Current workspace subscription state, credit balance, and active alerts."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    plan_id: str
    plan_name: str
    billing_interval: str
    status: str
    monthly_credit_limit: int
    credits_used: int
    credits_remaining: int
    current_period_start: datetime
    current_period_end: datetime
    payment_method_last4: str | None = None
    cancel_at_period_end: bool
    active_notifications: list[BillingNotificationResponse] = Field(default_factory=list)


class BillingInvoiceResponse(BaseModel):
    """Invoice summary for a billing transaction."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    subscription_id: uuid.UUID
    invoice_number: str
    plan_id: str
    billing_interval: str
    amount_cents: int
    currency: str
    status: str
    period_start: datetime
    period_end: datetime
    issued_at: datetime
    paid_at: datetime | None = None
    failure_reason: str | None = None


class BillingUsageRecordResponse(BaseModel):
    """Per-operation AI credit and estimated cost record."""

    id: uuid.UUID
    operation_type: str
    resource_id: str | None = None
    model_name: str | None = None
    input_tokens: int
    output_tokens: int
    credits_charged: int
    estimated_cost_usd: float
    created_at: datetime


class BillingUsageSummaryResponse(BaseModel):
    """Workspace credit balance, total estimated AI cost, and per-operation usage log."""

    workspace_id: uuid.UUID
    plan_id: str
    status: str
    monthly_credit_limit: int
    credits_used: int
    credits_remaining: int
    total_estimated_cost_usd: float
    period_start: datetime
    period_end: datetime
    records: list[BillingUsageRecordResponse]


class PaymentWebhookPayload(BaseModel):
    """Signature-verified payment provider webhook payload."""

    event_id: str = Field(min_length=1, max_length=128)
    event_type: Literal[
        "invoice.payment_failed",
        "invoice.payment_succeeded",
        "customer.subscription.deleted",
    ]
    workspace_id: uuid.UUID
    amount_cents: int | None = None
    failure_reason: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class PaymentWebhookResponse(BaseModel):
    """Result of processing a payment webhook event."""

    received: bool
    event_id: str
    event_type: str
    duplicate: bool = False
    subscription_status: str
