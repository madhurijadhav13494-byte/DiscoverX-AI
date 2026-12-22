from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.modules.ai_providers.schemas import LLMRequest, LLMResponse, ProviderListResponse
from app.modules.ai_providers.service import default_provider_registry, execute_llm_call
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext

router = APIRouter(prefix="/api/v1/ai-providers", tags=["ai-providers"])


@router.get("", response_model=ProviderListResponse)
def list_ai_providers(
    _ctx: Annotated[AuthContext, Depends(get_workspace_context)],
) -> ProviderListResponse:
    """List registered AI providers, models, pricing, and availability."""
    return default_provider_registry.list_configs()


@router.post("/complete", response_model=LLMResponse)
def run_ai_completion(
    payload: LLMRequest,
    _ctx: Annotated[AuthContext, Depends(get_workspace_context)],
) -> LLMResponse:
    """Execute an LLM call through the provider abstraction with fallback and cost tracking."""
    return execute_llm_call(payload)
