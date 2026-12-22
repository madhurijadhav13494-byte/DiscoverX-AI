from __future__ import annotations

import hashlib
import hmac
import json
import uuid

import httpx
import pytest
from app.core.config import Settings
from app.modules.billing.credits import enforce_credits, record_ai_usage
from app.modules.billing.models import (
    BillingInvoice,
    BillingNotification,
    BillingPayment,
    BillingPlan,
    BillingSubscription,
    BillingUsageTransaction,
)
from app.modules.content.models import ContentProject
from app.modules.notifications.models import Notification
from sqlalchemy.orm import Session, sessionmaker


def _sign_webhook(payload: dict[str, object], secret: str) -> tuple[bytes, str]:
    raw = json.dumps(payload).encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return raw, f"sha256={digest}"


@pytest.mark.anyio
async def test_billing_plans_and_checkout_monthly_annual(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))

    plans_res = await async_client.get("/api/v1/billing/plans")
    assert plans_res.status_code == 200
    plans = plans_res.json()
    assert [p["id"] for p in plans] == ["free", "creator", "pro", "agency"]
    assert plans[1]["monthly_price_cents"] == 2900
    assert plans[1]["annual_price_cents"] == 29000

    # Checkout Pro Annual
    checkout_res = await async_client.post(
        "/api/v1/billing/checkout",
        headers=owner_auth_headers,
        json={"plan_id": "pro", "billing_interval": "annual", "payment_method_last4": "8888"},
    )
    assert checkout_res.status_code == 201
    sub = checkout_res.json()
    assert sub["plan_id"] == "pro"
    assert sub["billing_interval"] == "annual"
    assert sub["status"] == "active"
    assert sub["monthly_credit_limit"] == 5000
    assert sub["payment_method_last4"] == "8888"

    with session_factory() as db:
        db_plans = db.query(BillingPlan).all()
        assert len(db_plans) == 4
        invoice = db.query(BillingInvoice).filter_by(workspace_id=ws_id).one()
        assert invoice.amount_cents == 79000
        assert invoice.status == "paid"
        payment = db.query(BillingPayment).filter_by(workspace_id=ws_id).one()
        assert payment.status == "succeeded"
        assert payment.payment_method_last4 == "8888"


@pytest.mark.anyio
async def test_billing_webhooks_failed_succeeded_and_canceled(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
    test_settings: Settings,
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))

    await async_client.post(
        "/api/v1/billing/checkout",
        headers=owner_auth_headers,
        json={"plan_id": "creator", "billing_interval": "monthly", "payment_method_last4": "4242"},
    )

    # 1. Failed payment webhook updates subscription to past_due and emits notifications
    fail_payload: dict[str, object] = {
        "event_id": f"evt_fail_{uuid.uuid4().hex[:8]}",
        "event_type": "invoice.payment_failed",
        "workspace_id": str(ws_id),
        "amount_cents": 2900,
        "failure_reason": "Card expired",
    }
    raw_fail, sig_fail = _sign_webhook(fail_payload, test_settings.billing_webhook_secret)
    fail_res = await async_client.post(
        "/api/v1/billing/webhooks/payment",
        content=raw_fail,
        headers={"Content-Type": "application/json", "X-Billing-Signature": sig_fail},
    )
    assert fail_res.status_code == 200
    assert fail_res.json()["subscription_status"] == "past_due"

    with session_factory() as db:
        billing_notifs = (
            db.query(BillingNotification)
            .filter_by(workspace_id=ws_id, notification_type="payment_failed", is_resolved=False)
            .all()
        )
        assert len(billing_notifs) == 1
        app_notifs = (
            db.query(Notification)
            .filter_by(workspace_id=ws_id, event_type="subscription_changed")
            .all()
        )
        assert len(app_notifs) >= 1

    # 2. Payment succeeded webhook restores active status and resolves billing notifications
    ok_payload: dict[str, object] = {
        "event_id": f"evt_ok_{uuid.uuid4().hex[:8]}",
        "event_type": "invoice.payment_succeeded",
        "workspace_id": str(ws_id),
        "amount_cents": 2900,
    }
    raw_ok, sig_ok = _sign_webhook(ok_payload, test_settings.billing_webhook_secret)
    ok_res = await async_client.post(
        "/api/v1/billing/webhooks/payment",
        content=raw_ok,
        headers={"Content-Type": "application/json", "X-Billing-Signature": sig_ok},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["subscription_status"] == "active"

    # 3. Subscription deleted webhook marks subscription canceled
    del_payload: dict[str, object] = {
        "event_id": f"evt_del_{uuid.uuid4().hex[:8]}",
        "event_type": "customer.subscription.deleted",
        "workspace_id": str(ws_id),
    }
    raw_del, sig_del = _sign_webhook(del_payload, test_settings.billing_webhook_secret)
    del_res = await async_client.post(
        "/api/v1/billing/webhooks/payment",
        content=raw_del,
        headers={"Content-Type": "application/json", "X-Billing-Signature": sig_del},
    )
    assert del_res.status_code == 200
    assert del_res.json()["subscription_status"] == "canceled"


@pytest.mark.anyio
async def test_billing_credit_limits_past_due_block_and_warnings(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
    test_settings: Settings,
) -> None:
    session_factory, seed = seeded_db
    ws_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))

    with session_factory() as db:
        project = ContentProject(
            workspace_id=ws_id,
            created_by_user_id=user_id,
            title="Credit Limit Project",
            topic="Billing Credit Limits",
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

    # Checkout Creator (1000 credits)
    await async_client.post(
        "/api/v1/billing/checkout",
        headers=owner_auth_headers,
        json={"plan_id": "creator", "billing_interval": "monthly"},
    )

    # Record usage crossing 80% threshold -> emits credit_warning notification
    with session_factory() as db:
        record_ai_usage(
            db,
            workspace_id=ws_id,
            user_id=user_id,
            operation_type="video_generation_generative_ai",
            resource_id="res-800",
            model_name="test-model",
            input_tokens=100,
            output_tokens=200,
            credits_charged=850,
            estimated_cost_usd=0.42,
        )
        warnings = (
            db.query(Notification).filter_by(workspace_id=ws_id, event_type="credit_warning").all()
        )
        assert len(warnings) == 1
        assert "85%" in warnings[0].title

        txs = db.query(BillingUsageTransaction).filter_by(workspace_id=ws_id).all()
        assert len(txs) == 1
        assert txs[0].credits_delta == -850
        assert txs[0].balance_after == 150

    # Mark subscription past_due via webhook -> paid AI operations blocked with 402
    fail_payload: dict[str, object] = {
        "event_id": f"evt_past_due_{uuid.uuid4().hex[:8]}",
        "event_type": "invoice.payment_failed",
        "workspace_id": str(ws_id),
        "failure_reason": "Declined",
    }
    raw_fail, sig_fail = _sign_webhook(fail_payload, test_settings.billing_webhook_secret)
    await async_client.post(
        "/api/v1/billing/webhooks/payment",
        content=raw_fail,
        headers={"Content-Type": "application/json", "X-Billing-Signature": sig_fail},
    )

    blocked = await async_client.post(
        f"/api/v1/content/projects/{project_id}/scripts",
        headers=owner_auth_headers,
        json={"topic": "Blocked while past_due"},
    )
    assert blocked.status_code == 402
    assert blocked.json()["error"]["code"] == "SUBSCRIPTION_INACTIVE"

    # Recover by downgrading to free -> active again, then exhaust credits
    recover_res = await async_client.post(
        "/api/v1/billing/recover",
        headers=owner_auth_headers,
        json={"action": "downgrade_to_free"},
    )
    assert recover_res.status_code == 200
    assert recover_res.json()["plan_id"] == "free"
    assert recover_res.json()["status"] == "active"

    with session_factory() as db:
        sub = db.query(BillingSubscription).filter_by(workspace_id=ws_id).one()
        assert sub.monthly_credit_limit == 100
        # Credits used is still 850 > 100, so enforce_credits raises INSUFFICIENT_CREDITS
        with pytest.raises(Exception) as exc_info:
            enforce_credits(db, ws_id, 10, "script_generation")
        assert getattr(exc_info.value, "code", None) == "INSUFFICIENT_CREDITS"
