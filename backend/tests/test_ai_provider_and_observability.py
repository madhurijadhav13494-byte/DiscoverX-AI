from __future__ import annotations

import json
import uuid

import httpx
import pytest
from app.agents.models import ProviderUsage
from app.agents.observability import list_provider_usage, record_provider_usage
from app.agents.provider import (
    OpenRouterProvider,
    ProviderExhaustedError,
    estimate_cost_usd,
    get_model_config,
)
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker


def test_model_registry_and_cost_estimation() -> None:
    openai_cfg = get_model_config("openai/gpt-4o-mini")
    anthropic_cfg = get_model_config("anthropic/claude-3.5-haiku")
    gemini_cfg = get_model_config("google/gemini-2.0-flash-001")

    assert openai_cfg.provider == "openai"
    assert anthropic_cfg.provider == "anthropic"
    assert gemini_cfg.provider == "gemini"

    cost = estimate_cost_usd("openai/gpt-4o-mini", input_tokens=1000, output_tokens=500)
    assert cost == pytest.approx(0.00045, abs=1e-6)


def test_openrouter_provider_retries_and_falls_back() -> None:
    seen_models: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        model = body["model"]
        seen_models.append(model)
        if model == "openai/gpt-4o-mini":
            return httpx.Response(503, json={"error": "upstream overloaded"})
        if model == "anthropic/claude-3.5-haiku":
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "Verified synthesis from Claude."}}],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 45, "total_tokens": 165},
                },
            )
        return httpx.Response(500, json={"error": "unexpected"})

    provider = OpenRouterProvider(
        api_key="sk-or-test-key",
        default_model="openai/gpt-4o-mini",
        fallback_models=["anthropic/claude-3.5-haiku", "google/gemini-2.0-flash-001"],
        max_retries=1,
        transport=httpx.MockTransport(handler),
    )

    resp = provider.generate("Verify VectorDB 2.0 claims.")
    assert resp.model_used == "anthropic/claude-3.5-haiku"
    assert resp.provider == "anthropic"
    assert resp.fallback_used is True
    assert resp.retries == 1
    assert resp.failures == 2
    assert resp.total_tokens == 165
    assert resp.estimated_cost_usd > 0
    assert seen_models == [
        "openai/gpt-4o-mini",
        "openai/gpt-4o-mini",
        "anthropic/claude-3.5-haiku",
    ]


def test_openrouter_provider_timeout_exhausts_chain() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    provider = OpenRouterProvider(
        api_key="sk-or-test-key",
        default_model="openai/gpt-4o-mini",
        fallback_models=["google/gemini-2.0-flash-001"],
        max_retries=0,
        timeout_seconds=0.5,
        transport=httpx.MockTransport(timeout_handler),
    )

    with pytest.raises(ProviderExhaustedError) as exc_info:
        provider.generate("Verify timeout handling")

    assert len(exc_info.value.attempts) == 2
    assert all(a["status"] == "timeout" for a in exc_info.value.attempts)


def test_record_and_list_provider_usage(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, seed_info = seeded_db
    ws_id = seed_info["workspace_primary_id"]
    assert isinstance(ws_id, uuid.UUID)

    with session_factory() as db:
        row = record_provider_usage(
            db,
            workspace_id=ws_id,
            provider="anthropic",
            model_name="anthropic/claude-3.5-haiku",
            status="completed",
            input_tokens=200,
            output_tokens=100,
            estimated_cost_usd=0.00056,
            retries=1,
            failures=1,
            fallback_used=True,
            duration_ms=420,
            commit=True,
        )
        assert row.total_tokens == 300
        assert row.fallback_used is True

        listed = list_provider_usage(db, workspace_id=ws_id)
        assert any(item.id == row.id for item in listed)
        persisted = db.scalar(select(ProviderUsage).where(ProviderUsage.id == row.id))
        assert persisted is not None
        assert persisted.retries == 1
        assert persisted.failures == 1
