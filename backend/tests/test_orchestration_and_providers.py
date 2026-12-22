from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from app.modules.ai_providers.providers import (
    AIProviderTimeoutError,
    BaseAIProvider,
    DeterministicAIProvider,
)
from app.modules.ai_providers.schemas import (
    FallbackTarget,
    LLMRequest,
    LLMResponse,
    ProviderModelConfig,
)
from app.modules.ai_providers.service import AIProviderRegistry, execute_llm_call
from app.modules.orchestration.registry import (
    BasePipelineAgent,
    default_agent_registry,
)
from app.modules.orchestration.schemas import (
    AgentExecutionContext,
    AgentStepResult,
)
from pydantic import BaseModel
from sqlalchemy.orm import Session


async def _register_and_login(
    async_client: httpx.AsyncClient,
    *,
    email: str = "orch@discoverx.ai",
) -> tuple[dict[str, str], str]:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Orchestration User",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["verification_token"]

    verify = await async_client.post("/api/v1/auth/verify-email", json={"token": token})
    assert verify.status_code == 200
    workspace_id = verify.json()["default_workspace_id"]

    login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert login.status_code == 200
    access_token = login.json()["access_token"]
    headers = {
        "Authorization": f"Bearer {access_token}",
        "X-Workspace-ID": workspace_id,
    }
    return headers, workspace_id


class _FlakyTimeoutProvider(BaseAIProvider):
    name = "flaky"
    default_model = "flaky-v1"

    def __init__(self) -> None:
        self.calls = 0

    def list_models(self) -> list[ProviderModelConfig]:
        return [
            ProviderModelConfig(
                provider_name=self.name,
                model_name=self.default_model,
                available=True,
            )
        ]

    def is_available(self) -> bool:
        return True

    def generate(
        self,
        request: LLMRequest,
        *,
        model_name: str,
        timeout_seconds: float,
    ) -> LLMResponse:
        del request, model_name, timeout_seconds
        self.calls += 1
        raise AIProviderTimeoutError("Simulated provider timeout")


def test_ai_provider_retries_and_fallback() -> None:
    registry = AIProviderRegistry()
    flaky = _FlakyTimeoutProvider()
    registry.register(flaky)
    registry.register(DeterministicAIProvider())

    sleeps: list[float] = []
    resp = execute_llm_call(
        LLMRequest(
            prompt="Summarize LangGraph orchestration",
            provider_name="flaky",
            model_name="flaky-v1",
            max_retries=2,
            timeout_seconds=5.0,
            fallback_chain=[
                FallbackTarget(
                    provider_name="deterministic",
                    model_name="deterministic-rule-v1",
                )
            ],
            metadata={"stage": "research", "topic": "LangGraph"},
        ),
        registry=registry,
        sleep_fn=sleeps.append,
    )

    assert flaky.calls == 3  # 1 initial + 2 retries
    assert len(sleeps) == 2
    assert resp.fallback_used is True
    assert resp.provider_used == "deterministic"
    assert resp.model_used == "deterministic-rule-v1"
    assert resp.retries_attempted == 2
    assert resp.input_tokens > 0
    assert resp.output_tokens > 0
    assert resp.estimated_cost_usd > 0


@pytest.mark.anyio
async def test_ai_providers_api_list_and_complete(async_client: httpx.AsyncClient) -> None:
    headers, _ = await _register_and_login(async_client, email="providers-api@discoverx.ai")

    list_res = await async_client.get("/api/v1/ai-providers", headers=headers)
    assert list_res.status_code == 200
    body = list_res.json()
    assert body["default_provider"] == "deterministic"
    provider_names = {p["provider_name"] for p in body["providers"]}
    assert {"deterministic", "openai", "anthropic"}.issubset(provider_names)

    comp_res = await async_client.post(
        "/api/v1/ai-providers/complete",
        headers=headers,
        json={
            "prompt": "Analyze Rust async ecosystem",
            "provider_name": "deterministic",
            "model_name": "deterministic-rule-v1",
        },
    )
    assert comp_res.status_code == 200
    comp = comp_res.json()
    assert comp["provider_used"] == "deterministic"
    assert comp["total_tokens"] > 0
    assert comp["estimated_cost_usd"] > 0


@pytest.mark.anyio
async def test_orchestration_hitl_approval_and_job_observability(
    async_client: httpx.AsyncClient,
) -> None:
    headers, _ = await _register_and_login(async_client, email="hitl@discoverx.ai")

    agents_res = await async_client.get("/api/v1/orchestration/agents", headers=headers)
    assert agents_res.status_code == 200
    agent_names = [a["name"] for a in agents_res.json()]
    assert agent_names[:5] == ["discovery", "research", "script", "video", "publishing"]

    idem_key = f"idem-{uuid.uuid4().hex}"
    start_res = await async_client.post(
        "/api/v1/orchestration/workflows",
        headers={**headers, "Idempotency-Key": idem_key},
        json={
            "topic": "Open-source LangGraph Multi-Agent Systems",
            "target_platforms": ["youtube", "linkedin"],
            "require_publish_approval": True,
        },
    )
    assert start_res.status_code == 202
    workflow = start_res.json()
    workflow_id = workflow["id"]
    job_id = workflow["background_job_id"]
    assert job_id is not None

    # Idempotency: repeating the same request returns the exact same workflow & job
    dup_res = await async_client.post(
        "/api/v1/orchestration/workflows",
        headers={**headers, "Idempotency-Key": idem_key},
        json={
            "topic": "Open-source LangGraph Multi-Agent Systems",
            "target_platforms": ["youtube", "linkedin"],
            "require_publish_approval": True,
        },
    )
    assert dup_res.status_code == 202
    assert dup_res.json()["id"] == workflow_id
    assert dup_res.json()["background_job_id"] == job_id

    # BackgroundTasks runs before client returns in ASGITransport, so workflow pauses at publishing
    detail_res = await async_client.get(
        f"/api/v1/orchestration/workflows/{workflow_id}",
        headers=headers,
    )
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["status"] == "waiting_approval"
    assert detail["approval_status"] == "pending"
    assert detail["current_step"] == "publishing"
    assert detail["completed_steps"] == ["discovery", "research", "script", "video"]
    assert len(detail["checkpoints"]) >= 5
    assert detail["total_input_tokens"] > 0
    assert detail["total_cost_usd"] > 0

    # Background job observability
    job_res = await async_client.get(f"/api/v1/jobs/{job_id}", headers=headers)
    assert job_res.status_code == 200
    job = job_res.json()
    assert job["id"] == job_id
    assert job["agent_name"] == "langgraph_orchestrator"
    assert job["state"] == "waiting_approval"
    assert job["progress_pct"] == 80
    assert job["model_name"] == "deterministic-rule-v1"
    assert job["total_tokens"] > 0
    assert job["estimated_cost_usd"] > 0
    assert job["output_reference"] == f"workflow_run:{workflow_id}"

    # Approve publishing -> resumes and completes
    approve_res = await async_client.post(
        f"/api/v1/orchestration/workflows/{workflow_id}/approval",
        headers=headers,
        json={"decision": "approve", "comment": "Looks great, ship it"},
    )
    assert approve_res.status_code == 200

    final_res = await async_client.get(
        f"/api/v1/orchestration/workflows/{workflow_id}",
        headers=headers,
    )
    assert final_res.status_code == 200
    final = final_res.json()
    assert final["status"] == "completed"
    assert final["approval_status"] == "approved"
    assert final["completed_steps"] == ["discovery", "research", "script", "video", "publishing"]
    assert "publishing" in final["state_json"]

    final_job = (await async_client.get(f"/api/v1/jobs/{job_id}", headers=headers)).json()
    assert final_job["state"] == "succeeded"
    assert final_job["progress_pct"] == 100


@pytest.mark.anyio
async def test_orchestration_hitl_rejection_blocks_publishing(
    async_client: httpx.AsyncClient,
) -> None:
    headers, _ = await _register_and_login(async_client, email="reject@discoverx.ai")
    start_res = await async_client.post(
        "/api/v1/orchestration/workflows",
        headers=headers,
        json={"topic": "Rejected Pipeline Topic", "require_publish_approval": True},
    )
    assert start_res.status_code == 202
    workflow_id = start_res.json()["id"]

    reject_res = await async_client.post(
        f"/api/v1/orchestration/workflows/{workflow_id}/approval",
        headers=headers,
        json={"decision": "reject", "comment": "Needs revision"},
    )
    assert reject_res.status_code == 200
    rejected = reject_res.json()
    assert rejected["status"] == "rejected"
    assert rejected["approval_status"] == "rejected"
    assert "publishing" not in rejected["completed_steps"]


class _TechComparisonOutput(BaseModel):
    compared_frameworks: list[str]
    winner: str


class _TechComparisonAgent(BasePipelineAgent):
    name = "technology_comparison"
    description = "Compares competing technologies for developer audiences."
    approved_tools = ("compare_benchmarks",)
    output_schema = _TechComparisonOutput

    def run(
        self,
        db: Session,
        state: dict[str, Any],
        ctx: AgentExecutionContext,
    ) -> AgentStepResult:
        del db, state
        out = _TechComparisonOutput(
            compared_frameworks=["LangGraph", "CrewAI"],
            winner="LangGraph",
        )
        return AgentStepResult(
            output_data={"technology_comparison": out.model_dump()},
            tools_used=["compare_benchmarks"],
            input_tokens=10,
            output_tokens=15,
            estimated_cost_usd=0.00003,
            provider_name=ctx.provider_name,
            model_name=ctx.model_name,
        )


@pytest.mark.anyio
async def test_extensible_agent_plugin_and_failure_recovery(
    async_client: httpx.AsyncClient,
) -> None:
    default_agent_registry.register(_TechComparisonAgent())
    headers, _ = await _register_and_login(async_client, email="extensible@discoverx.ai")

    # Start with unsupported platform so publishing fails, while extensible agent runs before it
    start_res = await async_client.post(
        "/api/v1/orchestration/workflows",
        headers=headers,
        json={
            "topic": "Agent Framework Comparison",
            "target_platforms": ["unsupported_network"],
            "require_publish_approval": False,
            "extra_agents": ["technology_comparison"],
        },
    )
    assert start_res.status_code == 202
    workflow_id = start_res.json()["id"]

    failed_res = await async_client.get(
        f"/api/v1/orchestration/workflows/{workflow_id}",
        headers=headers,
    )
    assert failed_res.status_code == 200
    failed = failed_res.json()
    assert failed["status"] == "failed"
    assert failed["failed_step"] == "publishing"
    assert "technology_comparison" in failed["completed_steps"]
    assert failed["state_json"]["technology_comparison"]["winner"] == "LangGraph"

    # Attempt recovery: resumes from publishing step without re-running earlier steps
    rec_res = await async_client.post(
        f"/api/v1/orchestration/workflows/{workflow_id}/recover",
        headers=headers,
    )
    assert rec_res.status_code == 200
    job_id = failed["background_job_id"]
    job_res = await async_client.get(f"/api/v1/jobs/{job_id}", headers=headers)
    assert job_res.status_code == 200
    assert job_res.json()["retry_count"] >= 1
