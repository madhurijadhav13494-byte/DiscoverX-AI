from __future__ import annotations

import hashlib
import hmac
import json
import uuid

import httpx
import pytest
from app.core.config import Settings
from app.modules.billing.models import BillingSubscription
from app.modules.content.models import ContentProject
from sqlalchemy.orm import Session, sessionmaker


def _sign_webhook(payload: dict[str, object], secret: str) -> tuple[bytes, str]:
    raw = json.dumps(payload).encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return raw, f"sha256={digest}"


@pytest.mark.anyio
async def test_billing_plans_checkout_upgrade_and_invoices_with_seeded_data(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    owner_headers = owner_auth_headers

    plans_res = await async_client.get("/api/v1/billing/plans")
    assert plans_res.status_code == 200
    plan_ids = [p["id"] for p in plans_res.json()]
    assert plan_ids == ["free", "creator", "pro", "agency"]

    # Checkout Creator Monthly
    checkout_res = await async_client.post(
        "/api/v1/billing/checkout",
        headers=owner_headers,
        json={"plan_id": "creator", "billing_interval": "monthly", "payment_method_last4": "4242"},
    )
    assert checkout_res.status_code == 201
    sub = checkout_res.json()
    assert sub["plan_id"] == "creator"
    assert sub["billing_interval"] == "monthly"
    assert sub["status"] == "active"
    assert sub["monthly_credit_limit"] == 1000
    assert sub["credits_remaining"] == 1000

    # Invoices available
    inv_res = await async_client.get("/api/v1/billing/invoices", headers=owner_headers)
    assert inv_res.status_code == 200
    invoices = inv_res.json()
    assert len(invoices) == 1
    assert invoices[0]["plan_id"] == "creator"
    assert invoices[0]["amount_cents"] == 2900
    assert invoices[0]["status"] == "paid"

    # Upgrade to Pro Annual
    upgrade_res = await async_client.post(
        "/api/v1/billing/upgrade",
        headers=owner_headers,
        json={"plan_id": "pro", "billing_interval": "annual"},
    )
    assert upgrade_res.status_code == 200
    upgraded = upgrade_res.json()
    assert upgraded["plan_id"] == "pro"
    assert upgraded["billing_interval"] == "annual"
    assert upgraded["monthly_credit_limit"] == 5000

    # Downgrade to Creator Monthly
    downgrade_res = await async_client.post(
        "/api/v1/billing/upgrade",
        headers=owner_headers,
        json={"plan_id": "creator", "billing_interval": "monthly"},
    )
    assert downgrade_res.status_code == 200
    assert downgrade_res.json()["plan_id"] == "creator"

    inv_res_after = await async_client.get("/api/v1/billing/invoices", headers=owner_headers)
    assert len(inv_res_after.json()) == 3


@pytest.mark.anyio
async def test_billing_failed_payment_webhook_and_recovery(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
    test_settings: Settings,
) -> None:
    _, seed = seeded_db
    owner_headers = owner_auth_headers
    ws_id = str(seed["workspace_primary_id"])

    # Subscribe first
    checkout_res = await async_client.post(
        "/api/v1/billing/checkout",
        headers=owner_headers,
        json={"plan_id": "pro", "billing_interval": "monthly"},
    )
    assert checkout_res.status_code == 201

    webhook_payload = {
        "event_id": f"evt_fail_{uuid.uuid4().hex[:8]}",
        "event_type": "invoice.payment_failed",
        "workspace_id": ws_id,
        "amount_cents": 7900,
        "failure_reason": "Insufficient funds",
    }
    raw_body, sig = _sign_webhook(webhook_payload, test_settings.billing_webhook_secret)

    # Reject invalid signature
    bad_res = await async_client.post(
        "/api/v1/billing/webhooks/payment",
        content=raw_body,
        headers={"Content-Type": "application/json", "X-Billing-Signature": "sha256=bad"},
    )
    assert bad_res.status_code == 401

    # Valid signature processes failure
    ok_res = await async_client.post(
        "/api/v1/billing/webhooks/payment",
        content=raw_body,
        headers={"Content-Type": "application/json", "X-Billing-Signature": sig},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["subscription_status"] == "past_due"
    assert ok_res.json()["duplicate"] is False

    # Duplicate webhook is idempotent
    dup_res = await async_client.post(
        "/api/v1/billing/webhooks/payment",
        content=raw_body,
        headers={"Content-Type": "application/json", "X-Billing-Signature": sig},
    )
    assert dup_res.status_code == 200
    assert dup_res.json()["duplicate"] is True

    # Subscription reflects past_due and recovery notification
    sub_res = await async_client.get("/api/v1/billing/subscription", headers=owner_headers)
    assert sub_res.status_code == 200
    sub_body = sub_res.json()
    assert sub_body["status"] == "past_due"
    assert len(sub_body["active_notifications"]) == 1
    assert "retry_payment" in sub_body["active_notifications"][0]["recovery_options"]

    # User recovers via retry_payment
    rec_res = await async_client.post(
        "/api/v1/billing/recover",
        headers=owner_headers,
        json={"action": "retry_payment"},
    )
    assert rec_res.status_code == 200
    assert rec_res.json()["status"] == "active"
    assert rec_res.json()["active_notifications"] == []


@pytest.mark.anyio
async def test_billing_credit_enforcement_and_usage_recording(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed = seeded_db
    owner_headers = owner_auth_headers
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))

    # Seed a content project and exhaust free-tier credits (95 of 100 used)
    with session_factory() as db:
        project = ContentProject(
            workspace_id=ws_id,
            created_by_user_id=user_id,
            title="Credit Gate Test Project",
            topic="AI Billing Guardrails",
            audience="creators",
            language="en",
            tone="educational",
            video_format="short",
            duration_seconds=60,
            platform="youtube",
            content_category="tech",
            status="draft",
        )
        db.add(project)
        db.commit()
        db.refresh(project)
        project_id = str(project.id)

    # Trigger initial subscription creation via GET /subscription
    sub_res = await async_client.get("/api/v1/billing/subscription", headers=owner_headers)
    assert sub_res.status_code == 200

    with session_factory() as db:
        sub = db.query(BillingSubscription).filter_by(workspace_id=ws_id).one()
        sub.credits_used = 95
        db.commit()

    # Paid AI operation (script generation = 10 credits) is rejected server-side
    blocked_res = await async_client.post(
        f"/api/v1/content/projects/{project_id}/scripts",
        headers=owner_headers,
        json={"topic": "AI Billing Guardrails"},
    )
    assert blocked_res.status_code == 402
    assert blocked_res.json()["error"]["code"] == "INSUFFICIENT_CREDITS"
    assert "Insufficient AI credits" in blocked_res.json()["error"]["message"]

    # Upgrade to Creator (1000 credits) and retry
    up_res = await async_client.post(
        "/api/v1/billing/checkout",
        headers=owner_headers,
        json={"plan_id": "creator", "billing_interval": "monthly"},
    )
    assert up_res.status_code == 201

    ok_script_res = await async_client.post(
        f"/api/v1/content/projects/{project_id}/scripts",
        headers=owner_headers,
        json={"topic": "AI Billing Guardrails"},
    )
    assert ok_script_res.status_code == 201

    # Usage and estimated cost recorded and visible via GET /billing/usage
    usage_res = await async_client.get("/api/v1/billing/usage", headers=owner_headers)
    assert usage_res.status_code == 200
    usage = usage_res.json()
    assert usage["credits_used"] == 10
    assert usage["credits_remaining"] == 990
    assert usage["total_estimated_cost_usd"] > 0
    assert len(usage["records"]) == 1
    assert usage["records"][0]["operation_type"] == "script_generation"
    assert usage["records"][0]["credits_charged"] == 10

    # Verify billing_plans, billing_payments, and billing_usage_transactions rows exist
    from app.modules.billing.models import BillingPayment, BillingPlan, BillingUsageTransaction

    with session_factory() as db:
        plans = db.query(BillingPlan).order_by(BillingPlan.sort_order.asc()).all()
        plan_ids = [p.id for p in plans]
        assert plan_ids == ["free", "creator", "pro", "agency"]

        payments = db.query(BillingPayment).filter_by(workspace_id=ws_id).all()
        assert len(payments) >= 1
        assert payments[0].status == "succeeded"
        assert payments[0].amount_cents == 2900

        txs = db.query(BillingUsageTransaction).filter_by(workspace_id=ws_id).all()
        assert len(txs) == 1
        assert txs[0].transaction_type == "debit"
        assert txs[0].operation_type == "script_generation"
        assert txs[0].credits_delta == -10
        assert txs[0].balance_after == 990
